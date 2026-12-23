# backend/source/dissect_engine.py
import logging
import json
import os
import subprocess
import threading
from collections import OrderedDict

import magic
import uuid

from dissect.target import Target
from dissect.target.tools.utils.cli import execute_function_on_target, find_functions, keychain
from dissect.target.helpers.keychain import KeyType
from dissect.target.plugins.os.windows.registry import RegistryPlugin
from dissect.cstruct import hexdump

logger = logging.getLogger(__name__)


# PERF: Target.open() on a large image is expensive (header parsing, volume
# discovery); every filesystem/registry request used to re-open the image.
# A small per-process LRU keeps the opened Target alive across requests.
# Keyed by (path, key_type, key_value) so two sources sharing a path with
# different encryption keys never collide. get_target() invalidates an entry
# automatically when the file's mtime/size changed (evidence replaced) and
# invalidate_target_cache() drops entries explicitly on source deletion.
_TARGET_CACHE_MAX = 8
_target_cache: "OrderedDict[tuple, tuple]" = OrderedDict()
_target_cache_lock = threading.Lock()


def _file_signature(path):
    try:
        st = os.stat(path)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def get_target(path, key_type=None, key_value=None):
    """Return a cached Target for `path`, opening it on first use.

    The cache entry is revalidated against the file signature; a changed
    image (new mtime/size) forces a fresh open.
    """
    cache_key = (path, key_type, key_value)
    signature = _file_signature(path)
    with _target_cache_lock:
        entry = _target_cache.get(cache_key)
        if entry is not None:
            entry_signature, target = entry
            if signature is not None and entry_signature == signature:
                _target_cache.move_to_end(cache_key)
                return target
            # Stale entry (file changed or disappeared) -> drop it.
            _target_cache.pop(cache_key, None)
            try:
                target.close()
            except Exception:
                pass

    if key_type == 'PASSPHRASE':
        keychain.register_key(key_type=KeyType.PASSPHRASE, value=key_value)
    if key_type == 'RECOVERY_KEY':
        keychain.register_key(key_type=KeyType.RECOVERY_KEY, value=key_value)
    target = Target.open(path)

    with _target_cache_lock:
        _target_cache[cache_key] = (signature, target)
        _target_cache.move_to_end(cache_key)
        while len(_target_cache) > _TARGET_CACHE_MAX:
            _, (_, evicted) = _target_cache.popitem(last=False)
            try:
                evicted.close()
            except Exception:
                pass
    return target


def invalidate_target_cache(path=None):
    """Drop cached Target(s) for a path (or all when path is None)."""
    with _target_cache_lock:
        if path is None:
            keys = list(_target_cache.keys())
        else:
            keys = [k for k in _target_cache if k[0] == path]
        for k in keys:
            _, target = _target_cache.pop(k)
            try:
                target.close()
            except Exception:
                pass


class DissectEngine:
    """
    DissectEngine is a class that provides an interface to interact with a target disk image.
    It allows for the execution of plugins, retrieval of plugin information, get a file, get the content of a directory.
    It can be initialized with a source object or a path to a disk image, along with optional key type and value for keychain registration for encryption.
    """
    def __init__(self, source=None,path=None,key_type=None,key_value=None):
        """
        Initializes the DissectEngine with a target disk image.
        Args:
            source (object, optional): A source object containing previous path and key information.
            path (str, optional): The path to the disk image.
            key_type (str, optional): The type of key to register in the keychain ('PASSPHRASE' or 'RECOVERY_KEY').
            key_value (str, optional): The value of the key to register in the keychain.
        """
        if source is not None:
            self.path = source.source_path
            key = source.source_key or {}
            self.target = get_target(
                self.path,
                key_type=key.get('key_type'),
                key_value=key.get('value'),
            )
            # Sprint 3: integrity is now verified PERIODICALLY by the
            # Celery Beat dispatcher (task.integrity_tasks) at an interval
            # configured by the administrator — not on every engine open
            # (hashing a large image on every access was too costly).
        elif path is not None:
            self.path = path
            self.target = get_target(path, key_type=key_type, key_value=key_value)

    def get_plugins(self)-> list:
        """
        Retrieves a list of available plugins for the target disk image.
        Returns:
            list: A list of dictionaries containing plugin names and their output types.
        """
        source_plugins = find_functions(target=self.target,patterns='*')
        list_plugins=[]
        for plugin in source_plugins[0]:
            name = plugin.name
            pg = {'name':name,'output':plugin.output,'doc':plugin.cls.__doc__}
            if name not in list_plugins:
                list_plugins.append(pg)
        return list_plugins

    def run_plugin(self,plugin:dict)-> list | str:
        """
        Executes a specified plugin on the target disk image with given parameters and return a list.
        Args:
            plugin (dict): A dictionary containing the plugin name and parameters.
            {'name': 'plugin_name', 'params': ['param1', ....], 'case': 'case_uuid', 'source': 'src_uuid'}
        Returns:
            str or list: The output of the plugin execution, either as a string or a list of json records.
        """
        functions = find_functions(target=self.target,patterns=plugin['name'])
        for function in functions[0]:
            output_type,value = execute_function_on_target(self.target,func=function,args=plugin['params'])
        if output_type == "default":
            return value
        elif output_type == "record":
            return self.records_to_json(records=value,case=plugin['case'],source=plugin['source'],plugin=plugin['name'])

    def plugin(self,plugin:dict):
        """
        Executes a specified plugin on the target disk image with given parameters and return a record.
        Args:
            plugin (dict): A dictionary containing the plugin name and parameters.
            {'name': 'plugin_name', 'params': ['param1', ....], 'case': 'case_uuid', 'source': 'src_uuid'}
        Returns:
            str or list: The output of the plugin execution, either as a string or a list of json records.
        """
        functions = find_functions(target=self.target,patterns=plugin['name'])
        for function in functions[0]:
            return  execute_function_on_target(self.target,func=function,args=plugin['params'])

    def run_plugin_generator(self,plugin:dict)-> iter:
        """
        Executes a specified plugin on the target disk image with given parameters and returns a generator.
        Args:
            plugin (dict): A dictionary containing the plugin name and parameters.
            {'name': 'plugin_name', 'params': ['param1', ....], 'case': 'case_uuid', 'source': 'src_uuid'}
        Returns:
            generator: A generator that yields JSON-compatible records from the plugin execution.
        """
        functions = find_functions(target=self.target,patterns=plugin['name'])
        for function in functions[0]:
            output_type,value = execute_function_on_target(self.target,func=function,args=plugin['params'])
        if output_type == "default":
            return value
        elif output_type == "record":
            return self.records_to_generator(records=value,case=plugin['case'],source=plugin['source'],plugin=plugin['name'])

    def records_to_json(self,records:list,case=None,source=None,plugin:str=None)-> list:
        """
        Converts a list of records into a JSON-compatible format.
        Args:
            records (list): A list of records, where each record is a named tuple.
        Returns:
            list: A list of dictionaries, each representing a record with keys as field names and values as strings.
        """
        records_json=[]
        for rec in records:
            records_json.append(self.convert_record_to_json(record=rec,case=case,source=source,plugin=plugin))
        return records_json

    def records_to_generator(self,records:list,case=None,source=None,plugin:str=None):
        records_generator = (self.convert_record_to_json(record=rec,case=case,source=source,plugin=plugin) for rec in records)
        return records_generator

    def convert_record_to_json(self,record,case=None,source=None,plugin:str=None)-> dict:
        """
        Converts a single record into a JSON-compatible format.
        Args:
            record: A single record, which is a named tuple.
        Returns:
            dict: A dictionary representing the record with keys as field names and values as strings.
        """
        rdict = record._asdict()
        record_js={}
        for (key, value) in rdict.items():
            if value != None:
                if key != 'linkefiles':
                    # Linked-file lists (compact prefetch) and other sequence
                    # values: JSON-encode instead of str() — str(list) gives
                    # Python repr garbage the UI cannot split back.
                    if isinstance(value, (list, tuple, set)):
                        record_js[key.replace('_','')]=json.dumps(
                            [str(v) for v in value])
                    else:
                        record_js[key.replace('_','')]=str(value)
            else:
                record_js[key.replace('_','')]="None_"
        # NOTE: no placeholder id here anymore. The task layer stamps a
        # content-derived stable id (_stable_doc_id) BEFORE pushing to
        # Meilisearch — a uuid4 here made every redelivery insert a
        # duplicate document. (Was set twice, identically, below.)
        if case is not None:
            record_js['case']=str(case)
        if source is not None:
            record_js['source']=str(source)
        if plugin is not None:
            record_js['plugin']=plugin
        return record_js

    def get_directory_content(self,path:str,case:str=None,source:str=None,with_hashes:bool=True)->list:
        """
        Retrieves the content of a specified directory on a given volume.
        Args:
            path (str): The path to the directory.
            volume (str): The number of the volume.
        Returns:
            list: A list of dictionaries containing metadata about files and directories in the specified path.

        PERF FIX (FS timeline): hashing a file means READING IT ENTIRELY —
        sha256 + md5 + sha1 = three full reads of every file, plus libmagic
        sniffing (yet another open+read). That dominated the wall-clock time
        of the filesystem timeline, which only uses atime/btime/ctime/mtime.
        Hashing is now OPT-IN: with_hashes=True keeps the File System
        explorer behaviour (subtype + hashes in the grid), and the FS
        timeline passes with_hashes=False — metadata only.
        """
        fs = self.target.fs
        fs_drc =[]
        try:
            contents = fs.scandir(path)
        except Exception:
            return []
        for c in contents:
            try:
                state = c.lstat()
            except Exception as lstat_e:
                try:
                    state = c.stat()
                except Exception as state_e:
                    logger.warning(
                        "FS scan: cannot stat entry %s (lstat: %s, stat: %s)",
                        c.path, lstat_e, state_e,
                    )
                    continue
                logger.warning(
                    "FS scan: lstat failed on %s, fell back to stat (%s)",
                    c.path, lstat_e,
                )
            if fs.is_dir(c.path):
                fs_drc.append({'name':c.name,'type':'drc','path':c.path,
                                'atime':state.st_atime_ns,
                                'btime':state.st_birthtime_ns,
                                'ctime':state.st_ctime_ns,
                                'mtime':state.st_mtime_ns,
                                'size':state.st_size,
                                'parent':path,
                                'case':str(case),
                                'source':str(source),
                                'id':str(uuid.uuid4()),
                                'plugin':'fs'
                                })
            elif fs.is_file(c.path):
                if with_hashes:
                    try:
                        file_magic = magic.from_buffer(fs.get(c.path).open().read(2048))
                        sha256 = fs.sha256(c.path)
                        md5 = fs.md5(c.path)
                        sha1 = fs.sha1(c.path)
                    except Exception as e:
                        # Forensic relevance: missing hashes on a file should be
                        # visible in logs (analyst may need to know hashing failed)
                        logger.warning("FS scan: hashing/magic failed for %s: %s", c.path, e)
                        file_magic =''
                        sha256=''
                        md5=''
                        sha1=''
                else:
                    # Metadata-only mode: no open(), no read, no hashing.
                    # Type stays derivable from size/name in the grid.
                    file_magic =''
                    sha256=''
                    md5=''
                    sha1=''
                fs_drc.append({'name':c.name,'type':'fls','path':c.path,'subtype':file_magic,
                                'atime':state.st_atime_ns,
                                'btime':state.st_birthtime_ns,
                                'ctime':state.st_ctime_ns,
                                'mtime':state.st_mtime_ns,
                                'size':state.st_size,
                                'sha256':sha256,
                                'sha1':sha1,
                                'md5':md5,
                                'fstype':state.st_fstype,
                                'uid':state.st_uid,
                                'gid':state.st_gid,
                                'attribute':state.st_file_attributes,
                                'parent': path,
                                'case':str(case),
                                'source':str(source),
                                'id':str(uuid.uuid4()),
                                'plugin':'fs'
                                })
            elif c.is_symlink():
                try:
                    sha256 = c.sha256()
                    md5 = c.md5()
                    sha1 = c.sha1()
                except Exception:
                    sha256 = ''
                    md5 = ''
                    sha1 = ''
                fs_drc.append({'name':c.name,'type':'link','path':c.path,
                                'atime':state.st_atime_ns,
                                'btime':state.st_birthtime_ns,
                                'ctime':state.st_ctime_ns,
                                'mtime':state.st_mtime_ns,
                                'size':state.st_size,
                                'sha256':sha256,
                                'sha1':sha1,
                                'md5':md5,
                                'uid':state.st_uid,
                                'gid':state.st_gid,
                                'attribute':state.st_file_attributes,
                                'parent':path,
                                'case':str(case),
                                'source':str(source),
                                'id':str(uuid.uuid4()),
                                'plugin':'fs'
                                })
        return fs_drc

    def get_file_hexdump(self,file_path:str)->list:
        """
        Retrieves the hexadecimal dump of a specified file on a given volume.
        Args:
            file_path (str): The path to the file.
            volume (str): The number of the volume.
        Returns:
            list: A list of dictionaries containing the address, hex value, and string representation of each line in the hex dump.
        """
        fs = self.target.fs

        hex_dump =  hexdump(fs.get(file_path).open().read(),output="string")
        lines = hex_dump.split('\n')
        result = []
        for line in lines:
            string = line.split('   ')[-1]
            address_HexValue = line.split('   ')[0].split(' ')

            entry = {
                'address': address_HexValue[0],
                'hexvalue': ' '.join(address_HexValue[1:10]) +' '+ ' '.join(address_HexValue[11:19]),
                'string': string
            }
            result.append(entry)
        return result

    def get_file(self,file_path:str)->str:
        """
        Retrieves the content of a specified file on a given volume.
        Args:
            file_path (str): The path to the file.
            volume (str): The number of the volume.
        Returns:
            str: The content of the file as a string.
        """
        fs = self.target.fs

        # ARCH: raising instead of RETURNING an exception as a value —
        # callers treated the error object as a file-like handle downstream
        # (obscure AttributeErrors far from the cause).
        return fs.get(file_path).open()

    def get_file_no_open(self,file_path:str):
        """
        Retrieves the content of a specified file on a given volume without opening it.
        Args:
            file_path (str): The path to the file.
            volume (str): The name of the volume.
        Returns:
            str: The content of the file as a string.
        """
        fs = self.target.fs

        # ARCH: raising instead of RETURNING an exception as a value
        return fs.get(file_path)

    def get_volumes(self)->list:
        """
        Retrieves a list of volumes available in the target disk image.
        Returns:
            list: A list of dictionaries containing volume name, number and size.
        """
        volumes = []
        fs = self.target.filesystems
        for f in fs:
            volumes.append({'name':f.volume.name,'number':f.volume.number,'size':f.volume.size})
        return volumes

    def run_hayabusa(self) -> list:
        """
        Executes the Hayabusa tool on the Windows event logs of the image.

        FIX (sprint 2): the original created/removed the temp dir INSIDE
        the loop, so only the last EVTX survived; the JSONL output was also
        returned unparsed while the caller expected parsed JSON objects.

        Now:
        - one temp dir per source, created ONCE before the loop
        - all EVTX files extracted into it, then hayabusa runs once
        - each JSONL line is json.loads()-ed into a dict
        - unreadable EVTX files are skipped (partial results are better
          than no results in forensic triage)
        - the temp dir is removed afterwards (best effort)
        """
        import json as _json
        import shlex
        import shutil
        import tempfile

        evt_path = "C:/Windows/System32/winevt/Logs/"
        # FIX: a shared /tmp/hayabusa_<name> dir collides between workers
        # processing the same image and leaks between runs; use a private
        # mkdtemp dir and always remove it in a finally block.
        tmp_dir = tempfile.mkdtemp(prefix="hayabusa_")
        try:
            try:
                evtx_folder = self.get_directory_content(evt_path)
            except Exception:
                return []
            extracted = 0
            for evtx in evtx_folder:
                try:
                    evtx_file = self.get_file_no_open(os.path.join(evt_path, evtx['name']))
                    out_path = os.path.join(tmp_dir, evtx['name'])
                    with open(out_path, 'wb') as f:
                        open_file = evtx_file.open()
                        f.write(open_file.readall())
                    extracted += 1
                except Exception:
                    continue

            if extracted == 0:
                return []

            # FIX: Hayabusa picks the output format from the file extension:
            # `.json` yields CSV, `.jsonl` yields JSON-lines. Without this the
            # CSV output made `_json.loads(line)` fail with
            # "Extra data: line 1 column 12".
            out_json = os.path.join(tmp_dir, "hayabusa.jsonl")
            # FIX: shell=True with interpolated paths (image name can contain
            # spaces/quotes/shell metacharacters) -> argv list, no shell.
            cmd = [
                "/backend/external/hayabusa/hayabusa", "dfir-timeline",
                "--no-wizard", "-d", tmp_dir, "-A", "-D", "-n", "-u",
                "-C", "-t", "jsonl", "-o", out_json,
            ]
            subprocess.check_output(cmd, shell=False)

            result_json = []
            with open(out_json, 'r') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        result_json.append(_json.loads(line))
                    except _json.JSONDecodeError:
                        # Skip any banner/progress line hayabusa interleaved.
                        continue
            return result_json
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # PERF FIX (registry clicks): RegistryPlugin.load_user_hives() re-parses
    # every hive FROM THE IMAGE on each call — the old code paid that cost on
    # BOTH /registry/keys/ and /registry/values/, i.e. on every tree expand
    # and every key click. The plugin object is now cached per target id and
    # reused; hives only load once per worker process (or per target reopen).
    def _registry(self):
        cached = getattr(self.target, '_disweb_registry_plugin', None)
        if cached is not None:
            return cached
        reg = RegistryPlugin(self.target)
        reg.load_user_hives()
        self.target._disweb_registry_plugin = reg
        return reg

    def get_registry_subkeys(self,path:str)->list:
        """
        Retrieves the subkeys of a specified registry path.
        Args:
            path (str): The registry path.
        Returns:
            list: A list of dictionaries containing subkey paths.
        """
        reg = self._registry()
        root = reg.root()
        key = root.get(path)
        subkeys_list = []
        subkeys = key.subkeys()
        for sub in subkeys:
            subkeys_list.append({
                'path':path+'\\'+sub.name,
                'name':sub.name,
                'id':str(uuid.uuid4()),
                'ts':sub.ts.timestamp()})
        return subkeys_list

    def get_registry_values(self,path:str)->list:
        """
        Retrieves the values of a specified registry path.
        Args:
            path (str): The registry path.
        Returns:
            list: A list of dictionaries containing value names, types, ts, and value.
        """
        reg = self._registry()
        root = reg.root()
        key = root.get(path)
        values_list = []
        values = key.values()
        for val in values:
            values_list.append({'name':val.name,'type':val.type,'value':str(val.value),'id':str(uuid.uuid4()),'ts':key.ts.timestamp()})
        subkeys = key.subkeys()
        for sub in subkeys:
            values_list.append({
                'type':'key',
                'value':'-',
                'name':sub.name,
                'id':str(uuid.uuid4()),
                'ts':sub.ts.timestamp()})
        return values_list
