// frontend/src/components/artefact/capa.tsx
/**
 * CAPA static-analysis results (Mandiant) — master/detail view.
 *
 * Top DataGrid: analysed programs (grouped by filename), one row per sample.
 * Bottom DataGrid: detected capabilities for the program selected above.
 *
 * Backend: task.tasks.source_capa indexes one Meili doc per capability
 * (plugin='capa'): MITRE ATT&CK / MBC mappings, namespace, scope, hash.
 * Launch happens from the file browser ("Analyze with CAPA" on an
 * executable), results are consulted here.
 */
import * as React from 'react';
import {
  DataGrid, type GridColDef, type GridRenderCellParams,
} from '@mui/x-data-grid';
import {
  Box, Chip, CircularProgress, IconButton, Link, Tooltip, Typography,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import { taskAPI } from '../api/api';
import { useNotifications } from '@toolpad/core';
import { ResizableArea } from '../ui/resizablearea';

const ATTACK_URL = (tid: string) =>
  tid ? `https://attack.mitre.org/techniques/${tid.replace('.', '/')}/` : undefined;

/** ATT&CK doc entry -> { id, path (Tactic::Technique::Subtechnique), url } */
const attackInfo = (e: any) => {
  if (typeof e === 'string') {
    const tid = e.match(/T\d{4}(?:\.\d{3})?/)?.[0] ?? '';
    return { id: tid, path: e.split('::')[0].trim(), url: ATTACK_URL(tid) };
  }
  const path = (e?.parts ?? []).filter(Boolean).join(' :: ');
  const id = e?.id ?? '';
  return { id, path: path || id, url: ATTACK_URL(id) };
};

/** MBC doc entry -> { id, path (Objective::Behavior[::Method]) } */
const mbcInfo = (e: any) => {
  if (typeof e === 'string') {
    const mid = e.match(/[CE]\d{4}/)?.[0] ?? '';
    return { id: mid, path: e.split('::')[0].trim() };
  }
  const path = (e?.parts ?? []).filter(Boolean).join(' :: ');
  const id = e?.id ?? '';
  return { id, path: path || id };
};

type CapaDoc = {
  id: string;
  rule_name: string;
  namespace: string;
  attck: any[];
  mbc: any[];
  scope: string;
  filename: string;
  sha256: string;
  match_count: number;
  ts: number;
};

export default function Capa(props: { source: any }) {
  const { source } = props;
  const [rows, setRows] = React.useState<CapaDoc[]>([]);
  const [total, setTotal] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const [selected, setSelected] = React.useState<string | undefined>(undefined);
  const [downloading, setDownloading] = React.useState<string | null>(null);
  const notification = useNotifications();

  const downloadReport = (filename: string) => {
    if (downloading) return;
    setDownloading(filename);
    taskAPI.capaReport(source.id_source, filename)
      .then((res: any) => {
        const blob = new Blob([res.data], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `capa_${filename.split(/[\\/]/).pop() || 'report'}.json`;
        a.click();
        URL.revokeObjectURL(url);
      })
      .catch((e: any) => notification.show(
        e?.response?.data?.detail || 'CAPA report download failed',
        { severity: 'error', autoHideDuration: 6000 }))
      .finally(() => setDownloading(null));
  };

  React.useEffect(() => {
    if (!source) return;
    let cancelled = false;
    const load = () => {
      taskAPI.capaResults(source.id_source, { limit: 1000 })
        .then((res) => {
          if (cancelled) return;
          const hits: CapaDoc[] = res.data?.hits ?? [];
          setRows(hits);
          setTotal(res.data?.total ?? 0);
          setError(null);
          setSelected((prev) =>
            prev && hits.some((h) => h.filename === prev)
              ? prev
              : hits[0]?.filename || undefined);
        })
        .catch(() => !cancelled && setError('Failed to load CAPA results.'));
    };
    load();
    // A capa run can take minutes: re-poll while analyses are in flight.
    const id = window.setInterval(load, 15000);
    return () => { cancelled = true; window.clearInterval(id); };
  }, [source]);

  // Group rows by analysed program (filename).
  const programs = React.useMemo(() => {
    const map = new Map<string, { filename: string; sha256: string; ts: number; rules: number; attcks: any[] }>();
    for (const r of rows) {
      const name = r.filename || '—';
      const p = map.get(name);
      if (p) {
        p.rules += 1;
        p.attcks.push(...(r.attck ?? []));
      } else {
        map.set(name, {
          filename: name, sha256: r.sha256 ?? '', ts: r.ts ?? 0,
          rules: 1, attcks: [...(r.attck ?? [])],
        });
      }
    }
    return [...map.values()];
  }, [rows]);

  const detections = React.useMemo(
    () => rows.filter((r) => (r.filename || '—') === selected),
    [rows, selected]);

  const programColumns: GridColDef[] = [
    {
      field: 'filename', headerName: 'Program', flex: 1,
      renderCell: (p: GridRenderCellParams) => (
        <Tooltip title={p.value as string}>
          <Typography variant="body2" noWrap sx={{ fontFamily: 'monospace' }}>{p.value}</Typography>
        </Tooltip>
      ),
    },
    { field: 'rules', headerName: 'Capabilities', width: 120, type: 'number' },
    {
      field: 'attcks', headerName: 'ATT&CK', width: 220,
      renderCell: (p: GridRenderCellParams) => {
        // distinct technique ids across all rules of the program
        const seen = new Map<string, string>();
        for (const a of ((p.value as any[]) ?? [])) {
          const { id, path } = attackInfo(a);
          if (id && !seen.has(id)) seen.set(id, path);
        }
        return (
          <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
            {[...seen.entries()].slice(0, 3).map(([id, path]) => (
              <Tooltip key={id} title={`ATT&CK: ${path} [${id}]`}>
                <Link href={ATTACK_URL(id)} target="_blank" rel="noreferrer"
                      onClick={(e: React.MouseEvent) => e.stopPropagation()}>
                  <Chip size="small" color="warning" variant="outlined" label={id} />
                </Link>
              </Tooltip>
            ))}
            {seen.size > 3 && <Chip size="small" label={`+${seen.size - 3}`} />}
          </Box>
        );
      },
    },
    {
      field: 'sha256', headerName: 'SHA-256', width: 150,
      renderCell: (p: GridRenderCellParams) => (
        <Tooltip title={p.value}>
          <Typography variant="caption" sx={{ fontFamily: 'monospace' }}>
            {String(p.value ?? '').slice(0, 12)}…
          </Typography>
        </Tooltip>
      ),
    },
    {
      field: 'ts', headerName: 'Sample mtime', width: 170, type: 'dateTime',
      valueFormatter: (v) => (v ? new Date(Number(v) * 1000).toLocaleString() : '—'),
    },
    {
      field: 'actions', headerName: '', width: 70, sortable: false, filterable: false,
      renderCell: (p: GridRenderCellParams) => (
        <Tooltip title="Download the raw CAPA JSON report">
          <span>
            <IconButton size="small"
                        disabled={downloading !== null}
                        onClick={(e) => {
                          e.stopPropagation();
                          downloadReport(p.row.filename);
                        }}>
              {downloading === p.row.filename
                ? <CircularProgress size={18} />
                : <DownloadIcon fontSize="small" />}
            </IconButton>
          </span>
        </Tooltip>
      ),
    },
  ];

  const detectionColumns: GridColDef[] = [
    {
      field: 'attck', headerName: 'ATT&CK', width: 220,
      renderCell: (p: GridRenderCellParams) => (
        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
          {((p.value as any[]) ?? []).slice(0, 3).map((a, i) => {
            const { id, path, url } = attackInfo(a);
            return (
              <Tooltip key={`${id}-${i}`} title={`ATT&CK: ${path}${id ? ` [${id}]` : ''}`}>
                {url ? (
                  <Link href={url} target="_blank" rel="noreferrer"
                        onClick={(e: React.MouseEvent) => e.stopPropagation()}>
                    <Chip size="small" color="warning" variant="outlined" label={id || path} />
                  </Link>
                ) : (
                  <Chip size="small" color="warning" variant="outlined" label={id || path} />
                )}
              </Tooltip>
            );
          })}
          {(((p.value as any[]) ?? []).length > 3) &&
            <Chip size="small" label={`+${((p.value as any[]).length - 3)}`} />}
        </Box>
      ),
    },
    {
      field: 'mbc', headerName: 'MBC', width: 180,
      renderCell: (p: GridRenderCellParams) => {
        const vals = (p.value as any[]) ?? [];
        return (
          <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
            {vals.slice(0, 2).map((m, i) => {
              const { id, path } = mbcInfo(m);
              return (
                <Tooltip key={`${id}-${i}`} title={`MBC: ${path}${id ? ` [${id}]` : ''}`}>
                  <Chip size="small" color="info" variant="outlined" label={id || path} />
                </Tooltip>
              );
            })}
            {vals.length > 2 && <Chip size="small" label={`+${vals.length - 2}`} />}
          </Box>
        );
      },
    },
    { field: 'namespace', headerName: 'Namespace', flex: 1 },
    {
      field: 'rule_name', headerName: 'Capability', flex: 1,
      renderCell: (p: GridRenderCellParams) => (
        <Tooltip title={p.value as string}>
          <Typography variant="body2" noWrap>{p.value}</Typography>
        </Tooltip>
      ),
    },
    { field: 'scope', headerName: 'Scope', width: 110 },
    {
      field: 'match_count', headerName: 'Matches', width: 90, type: 'number',
    },
  ];

  if (!source) return null;

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
      {error && <Typography color="error" variant="caption" sx={{ px: 2 }}>{error}</Typography>}

      {/* Analysed programs (master) */}
      <Typography variant="subtitle2" sx={{ px: 1, pt: 0.5 }}>Analysed programs</Typography>
      <ResizableArea storageKey="grid-capa-programs-height" defaultHeight={220} minHeight={220}>
        <DataGrid
          rows={programs}
          getRowId={(r) => r.filename}
          columns={programColumns}
          rowCount={programs.length}
          loading={false}
          slotProps={{ toolbar: { showQuickFilter: true } }}
          showToolbar
          disableRowSelectionOnClick
          onRowClick={(p) => setSelected(p.row.filename)}
          rowSelectionModel={selected
            ? { type: 'include', ids: new Set<string>([selected]) }
            : undefined}
          localeText={{
            noRowsLabel: 'No CAPA findings yet — launch an analysis from the file browser.',
          }}
        />
      </ResizableArea>

      {/* Detections for the selected program (detail) */}
      <Typography variant="subtitle2" sx={{ px: 1, pt: 0.5 }}>
        Capabilities — {selected || 'select a program above'}
      </Typography>
      <ResizableArea storageKey="grid-capa-detections-height" defaultHeight={380} minHeight={380}>
        <DataGrid
          rows={detections}
          getRowId={(r) => r.id}
          columns={detectionColumns}
          rowCount={detections.length}
          loading={false}
          initialState={{
            sorting: { sortModel: [{ field: 'namespace', sort: 'asc' }] },
          }}
          slotProps={{ toolbar: { showQuickFilter: true } }}
          showToolbar
          disableRowSelectionOnClick
          localeText={{
            noRowsLabel: selected
              ? 'No capabilities for this program.'
              : 'Select a program above to see its capabilities.',
          }}
        />
      </ResizableArea>
    </Box>
  );
}
