// frontend/src/components/artefact/capa.tsx
/**
 * CAPA static-analysis results (Mandiant) — one row per matched rule.
 *
 * Backend: task.tasks.source_capa indexes one Meili doc per capability
 * (plugin='capa'): MITRE ATT&CK mappings, namespace, scope, sample hash.
 * Launch happens from the file browser ("Analyze with CAPA" on an
 * executable), results are consulted here.
 */
import * as React from 'react';
import {
  DataGrid, type GridColDef, type GridRenderCellParams,
} from '@mui/x-data-grid';
import { Box, Chip, Link, Tooltip, Typography } from '@mui/material';
import { taskAPI } from '../api/api';
import { ResizableArea } from '../ui/resizablearea';

const ATTACK_URL = (tech: string) => {
  // "Defense Evasion, Obfuscated Files or Information :: T1027.005"
  const tid = tech.match(/T\d{4}(?:\.\d{3})?/)?.[0];
  return tid ? `https://attack.mitre.org/techniques/${tid.replace('.', '/')}/` : null;
};

/** tactic label :: technique id -> short chip label */
const attackParts = (entry: string) => {
  const tid = entry.match(/T\d{4}(?:\.\d{3})?/)?.[0] ?? '';
  const label = entry.split('::')[0].trim();
  return { tid, label };
};

type CapaDoc = {
  id: string;
  rule_name: string;
  namespace: string;
  attck: string[];
  mbc: string[];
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
  // capa tasks are keyed by type "capa:<path>" — poll the generic list
  // via a periodic reload instead of one per-file useTaskStatus here.
  const [, setPollTick] = React.useState(0);

  React.useEffect(() => {
    if (!source) return;
    let cancelled = false;
    const load = () => {
      setPollTick((t) => t + 1);
      taskAPI.capaResults(source.id_source, { limit: 1000 })
        .then((res) => {
          if (cancelled) return;
          setRows(res.data?.hits ?? []);
          setTotal(res.data?.total ?? 0);
          setError(null);
        })
        .catch(() => !cancelled && setError('Failed to load CAPA results.'));
    };
    load();
    // A capa run can take minutes: re-poll while analyses are in flight.
    const id = window.setInterval(load, 15000);
    return () => { cancelled = true; window.clearInterval(id); };
  }, [source]);

  const columns: GridColDef[] = [
    {
      field: 'attck', headerName: 'ATT&CK', width: 260,
      renderCell: (p: GridRenderCellParams) => (
        <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
          {((p.value as string[]) ?? []).slice(0, 3).map((t) => {
            const { tid, label } = attackParts(t);
            const url = ATTACK_URL(t);
            return (
              <Tooltip key={t} title={t}>
                {url ? (
                  <Link href={url} target="_blank" rel="noreferrer"
                        onClick={(e) => e.stopPropagation()}>
                    <Chip size="small" color="warning" variant="outlined" label={tid || label} />
                  </Link>
                ) : (
                  <Chip size="small" variant="outlined" label={label} />
                )}
              </Tooltip>
            );
          })}
          {(((p.value as string[]) ?? []).length > 3) &&
            <Chip size="small" label={`+${((p.value as string[]).length - 3)}`} />}
        </Box>
      ),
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
    {
      field: 'filename', headerName: 'Sample', flex: 1,
      valueGetter: (_v, row) => row.filename ?? '—',
    },
    {
      field: 'ts', headerName: 'Sample mtime', width: 170, type: 'dateTime',
      valueFormatter: (v) => (v ? new Date(Number(v) * 1000).toLocaleString() : '—'),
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
  ];

  if (!source) return null;

  return (
    <ResizableArea storageKey="grid-capa-height" defaultHeight={420} minHeight={200}>
      {error && <Typography color="error" variant="caption" sx={{ px: 2 }}>{error}</Typography>}
      <DataGrid
        rows={rows}
        getRowId={(r) => r.id}
        columns={columns}
        rowCount={total}
        loading={false}
        initialState={{
          sorting: { sortModel: [{ field: 'namespace', sort: 'asc' }] },
        }}
        slotProps={{ toolbar: { showQuickFilter: true } }}
        showToolbar
        disableRowSelectionOnClick
        localeText={{ noRowsLabel: 'No CAPA findings yet — launch an analysis from the file browser.' }}
      />
    </ResizableArea>
  );
}
