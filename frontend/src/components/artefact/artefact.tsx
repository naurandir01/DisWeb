// frontend/src/components/artefact/artefact.tsx
'use client'
import { TabContext, TabList, TabPanel } from '@mui/lab';
import { Box, InputAdornment, Stack, Tab, TextField, Typography } from '@mui/material';
import { Clear, Search } from '@mui/icons-material';
import * as React from 'react';
import ArtefactDataGrid from './artefactdatagrid';
import Prefetch from './prefetch';
import Hayabusa from './hayabusa';
import Capa from './capa';
import Registry from './registry';
import SruNetwork from './srunetwork';
import Events from './event';

const plugins_not_to_show_list = [
    'mft_timeline','yara','mft','activity','os','ips','hostname','version','architecture',
    'example_yield','example_none','example_record','example','loaders','plugins','walkfs',
    'timezone','language','ntversion','domain','keys','pathenvironment','qfind',"_dpapi_keyprovider_keychain.keys",
    "_dpapi_keyprovider_lsa_defaultpassword.keys","_dpapi_keyprovider_credhist.keys","_dpapi_keyprovider_empty.keys"
]

const plugins_not_to_show_panel = [
    'mft_timeline','yara','mft','activity','os','ips','hostname','version','architecture',
    'example_yield','example_none','example_record','example','loaders','plugins','walkfs',
    'timezone','language','ntversion','domain','keys','regf','evtx','pathenvironment','sru.network_data','qfind',"_dpapi_keyprovider_lsa_defaultpassword.keys",
    "_dpapi_keyprovider_keychain.keys","_dpapi_keyprovider_credhist.keys","_dpapi_keyprovider_empty.keys",
    'prefetch'   // dedicated master/detail view instead of the generic grid
]

export default function Artefact(props: any){
    const [source,setSource] = React.useState(props.source)
    const [value,setValue] = React.useState('browser.history')

    // Quick-jump search: filters the plugin tab list
    const [tabSearch, setTabSearch] = React.useState('')

    const allPlugins = React.useMemo(() =>
        source.source_plugins
            .filter((artefact: any) => !plugins_not_to_show_list.includes(artefact.name))
            .sort((a: any, b: any) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }))
    , [source.source_plugins])

    const visiblePlugins = React.useMemo(() =>
        tabSearch
            ? allPlugins.filter((a: any) => a.name.toLowerCase().includes(tabSearch.toLowerCase()))
            : allPlugins
    , [allPlugins, tabSearch])

    // PERF: only mount the TabPanel content of tabs the user has actually
    // opened. Previously EVERY tab mounted on page load, firing ~2 HTTP
    // requests (Meilisearch + task status) per plugin simultaneously.
    const [visitedTabs,setVisitedTabs] = React.useState<Set<string>>(()=>{
        const s = new Set<string>([value]);
        return s;
    });

    const handleChange = (event: React.SyntheticEvent, newValue: string) => {
        setVisitedTabs(prev=>{
            const next = new Set(prev)
            next.add(newValue)
            return next
        })
        setValue(newValue)
    }

    return(
        <Box sx={{flexGrow:1, display:'flex', flex:1, maxWidth:'100%', height:'calc(100vh - 120px)', overflow:'hidden'}}>
            <TabContext value={value} >
                {/* Left column: quick-jump search + scrollable plugin list */}
                <Stack sx={{minWidth:230, maxWidth:280, borderRight:1, borderColor:'divider', height:'100%'}}>
                    <TextField
                        size="small"
                        placeholder="Search a plugin…"
                        value={tabSearch}
                        onChange={(e) => setTabSearch(e.target.value)}
                        sx={{m: 1}}
                        slotProps={{
                            input: {
                                startAdornment: (
                                    <InputAdornment position="start">
                                        <Search fontSize="small" color="action"/>
                                    </InputAdornment>
                                ),
                                endAdornment: tabSearch ? (
                                    <InputAdornment position="end">
                                        <Clear fontSize="small"
                                               sx={{cursor:'pointer', color:'text.secondary'}}
                                               onClick={() => setTabSearch('')}/>
                                    </InputAdornment>
                                ) : undefined,
                            },
                        }}
                    />
                    <TabList
                        onChange={handleChange}
                        orientation='vertical'
                        variant="scrollable"
                        scrollButtons
                        sx={{
                            flexGrow:1,
                            overflowY:'auto',
                            '& .MuiTabs-indicator': {display:'none'},
                        }}
                    >
                        {
                            visiblePlugins.map((artefact: any)=>{
                                return(
                                    <Tab label={<Typography variant="caption" noWrap>{artefact.name}</Typography>} value={artefact.name} key={source.source_name+'-'+artefact.name}/>
                                )
                            })
                        }
                        {
                            (!tabSearch || 'hayabusa'.includes(tabSearch.toLowerCase())) && source.source_os == 'windows'
                                ? <Tab label='hayabusa' value={'hayabusa'} key={source.source_name+'-hayabusa'}/>
                                : null
                        }
                        {
                            // CAPA is not a Dissect plugin: dedicated tab on
                            // every source (samples can come from any evidence)
                            (!tabSearch || 'capa'.includes(tabSearch.toLowerCase()))
                                ? <Tab label='capa' value={'capa'} key={source.source_name+'-capa'}/>
                                : null
                        }
                        {
                            visiblePlugins.length === 0 && (!source.source_os || !source.source_os.startsWith('win')) &&
                            <Typography variant="caption" color="text.secondary" sx={{p:2}}>No plugin matches “{tabSearch}”</Typography>
                        }
                    </TabList>
                </Stack>
                {
                     source.source_plugins
                        .filter((artefact: any) =>!plugins_not_to_show_panel.includes(artefact.name))
                        .sort((a: any, b: any) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }))
                        .map((artefact: any)=>{
                            return(
                                // Mount only visited tabs: avoids fetching every
                                // plugin's data when the page opens
                                visitedTabs.has(artefact.name) ?
                                <TabPanel value={artefact.name} key={'columns-'+artefact.name} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                                    <ArtefactDataGrid source={props.source} id={artefact.name} columns={[]} artefact={artefact}/>
                                </TabPanel>
                                :null
                            )
                        })
                }
                {
                    source.source_os == 'windows' && visitedTabs.has('prefetch') ?
                        <TabPanel value={'prefetch'} key={'prefetch'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <Prefetch source={props.source} artefact={{name:'prefetch'}}/>
                        </TabPanel>:null
                }
                {
                    source.source_os == 'windows' && visitedTabs.has('hayabusa') ?
                        <TabPanel value={'hayabusa'} key={'hayabusa'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <Hayabusa source={props.source}/>
                        </TabPanel>:null
                }
                {
                    visitedTabs.has('capa') ?
                        <TabPanel value={'capa'} key={'capa'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <Capa source={props.source}/>
                        </TabPanel>:null
                }
                {
                    source.source_os == 'windows' && visitedTabs.has('regf') ?
                        <TabPanel value={'regf'} key={'regf'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <Registry source={props.source}/>
                        </TabPanel>:null
                }
                {
                    source.source_os == 'windows' && visitedTabs.has('evtx') ?
                        <TabPanel value={'evtx'} key={'evtx'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <Events source={props.source}/>
                        </TabPanel>:null
                }
                {
                    source.source_os == 'windows' && visitedTabs.has('sru.network_data') ?
                        <TabPanel value={'sru.network_data'} key={'sru.network_data'} sx={{width:'95%', height:'100%', overflow:'auto', p:1.5}}>
                            <SruNetwork source={props.source}/>
                        </TabPanel>:null
                }
            </TabContext>
        </Box>
    )
}
