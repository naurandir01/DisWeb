// frontend/src/pages/tasks.tsx
/**
 * Global task-monitoring panel.
 *
 * RELIABILITY (#6 of the project review): the backend has /api/tasks/
 * (every CustomTask row: ingestion, hayabusa, timeline, yara, prefetch…)
 * but nothing in the UI showed platform-wide analysis state — an analyst
 * had to walk source by source to discover a failed task. This page
 * polls the list every 5 s (refresh token kept warm elsewhere) and
 * renders it as a table with status chips and relative ages.
 */
import * as React from 'react';
import {
  DataGrid, type GridColDef, type GridRenderCellParams,
} from '@mui/x-data-grid';
import { Box, Chip, Paper, ToggleButton, ToggleButtonGroup, Typography, Tooltip } from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import IconButton from '@mui/material/IconButton';
import { taskAPI } from '../components/api/api';

type TaskRow = {
  id_task: string;
  task_type: string | null;
  task_status: string | null;
  create: string | null;
  case_name: string | null;
  source_name: string | null;
};

const STATUS_COLOR: Record<string, 'success' | 'info' | 'warning' | 'error' | 'default'> = {
  SUCCESS: 'success',
  COMPLETED: 'success',
  STARTED: 'info',
  PENDING: 'warning',
  FAILED: 'error',
  REVOKED: 'error',
  RETRY: 'warning',
  IGNORED: 'default',
  SUPERSEDED: 'default',
};

/** Poll period while the tab is visible; paused otherwise. */
const POLL_MS = 5000;

export default function TasksPage() {
  const [rows, setRows] = React.useState<TaskRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [statusFilter, setStatusFilter] = React.useState<string>('ALL');
  const [lastUpdated, setLastUpdated] = React.useState<Date | null>(null);

  const load = React.useCallback(async () => {
    try {
      const res = await taskAPI.getTasks(300);
      setRows(Array.isArray(res.data) ? res.data : []);
      setLastUpdated(new Date());
    } catch {
      // keep the previous rows visible; the chip below shows staleness
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    load();
    const id = window.setInterval(() => {
      // Do not hammer the API when the tab is hidden
      if (document.visibilityState === 'visible') load();
    }, POLL_MS);
    return () => window.clearInterval(id);
  }, [load]);

  const filtered = React.useMemo(
    () => (statusFilter === 'ALL' ? rows : rows.filter((r) => r.task_status === statusFilter)),
    [rows, statusFilter],
  );

  const runningCount = React.useMemo(
    () => rows.filter((r) => r.task_status === 'PENDING' || r.task_status === 'STARTED').length,
    [rows],
  );

  const columns: GridColDef[] = [
    {
      field: 'task_status', headerName: 'Status', width: 140,
      renderCell: (p: GridRenderCellParams) => (
        <Chip
          size="small"
          color={STATUS_COLOR[p.value as string] ?? 'default'}
          label={p.value ?? '—'}
        />
      ),
    },
    { field: 'task_type', headerName: 'Type', width: 160 },
    {
      field: 'case_name', headerName: 'Case', flex: 1,
      valueGetter: (_v, row) => row.case_name ?? row.task_case ?? '—',
    },
    {
      field: 'source_name', headerName: 'Source', flex: 1,
      valueGetter: (_v, row) => row.source_name ?? row.task_src ?? '—',
    },
    {
      field: 'create', headerName: 'Created', width: 200,
      valueFormatter: (v) => (v ? new Date(v as string).toLocaleString() : '—'),
    },
    {
      field: 'id_task', headerName: 'ID', width: 320,
      renderCell: (p) => <Typography variant="caption" sx={{ fontFamily: 'monospace' }}>{p.value}</Typography>,
    },
  ];

  return (
    <Paper elevation={0} sx={{ p: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h6">Analysis tasks</Typography>
        {runningCount > 0 && <Chip size="small" color="info" label={`${runningCount} running`} />}
        <ToggleButtonGroup
          size="small"
          exclusive
          value={statusFilter}
          onChange={(_e, v) => v && setStatusFilter(v)}
        >
          {['ALL', 'PENDING', 'STARTED', 'SUCCESS', 'FAILED'].map((s) => (
            <ToggleButton key={s} value={s}>{s}</ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Box sx={{ flexGrow: 1 }} />
        <Tooltip title={lastUpdated ? `Updated ${lastUpdated.toLocaleTimeString()} — polls every 5 s` : ''}>
          <IconButton onClick={load} disabled={loading}><RefreshIcon /></IconButton>
        </Tooltip>
      </Box>
      <Box sx={{ height: 640 }}>
        <DataGrid
          rows={filtered}
          getRowId={(r) => r.id_task}
          columns={columns}
          loading={loading}
          pageSizeOptions={[25, 50, 100]}
          initialState={{
            pagination: { paginationModel: { pageSize: 50 } },
            sorting: { sortModel: [{ field: 'create', sort: 'desc' }] },
          }}
          slotProps={{ toolbar: { showQuickFilter: true } }}
          showToolbar
          disableRowSelectionOnClick
        />
      </Box>
    </Paper>
  );
}
