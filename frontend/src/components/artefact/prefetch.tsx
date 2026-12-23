// frontend/src/components/artefact/prefetch.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Stack, Typography } from '@mui/material';
import { DataGrid, GridColDef } from '@mui/x-data-grid';
import { artefactAPI } from '../api/api';
import { useTaskStatus } from '../parametre/usetaskstatus';
import { ResizableArea } from '../ui/resizablearea';

/**
 * Prefetch view (compact plugin shape).
 *
 * Master grid: one row per prefetch entry — Timestamp (most recent run),
 * Prefetch (executable name), RunCount.
 * Detail grid: clicking a row reveals the linked files of that entry
 * (Timestamp = latest run of the entry, Linkedfile), below the master.
 */

const MASTER_COLS: GridColDef[] = [
    {
        field: 'ts', headerName: 'Timestamp', width: 190,
        valueFormatter: (v: any) => v ? new Date(v).toLocaleString() : '',
    },
    { field: 'filename', headerName: 'Prefetch', flex: 1 },
    {
        field: 'runcount', headerName: 'RunCount', width: 110, type: 'number',
    },
];

const DETAIL_COLS: GridColDef[] = [
    {
        field: 'ts', headerName: 'Timestamp', width: 190,
        valueFormatter: (v: any) => v ? new Date(v).toLocaleString() : '',
    },
    { field: 'linkedfile', headerName: 'Linked file', flex: 1 },
];

export default function Prefetch(props: any) {
    const source = props.source
    const [rows, setRows] = React.useState<any[]>([])
    const [selected, setSelected] = React.useState<any | null>(null)
    const [loading, setLoading] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)

    const { status: taskStatus } = useTaskStatus(source.id_source, props.artefact?.name ?? 'prefetch', {
        onDataReady: () => setReload(t => t + 1),
    })
    const [reload, setReload] = React.useState(0)

    React.useEffect(() => {
        let active = true
        setLoading(true)
        artefactAPI.getSourceArtefact(source.id_source, 'prefetch', {
            params: {
                // Same server-side filter as the generic grid — without it the
                // request has no query string and the index ignores the plugin.
                filter: `source = '${source.id_source}' AND plugin = 'prefetch'`,
                offset: 0,
                limit: 1000,
            },
        })
            .then(res => {
                if (!active) return
                // Compact records arrive with linkedfiles as a JSON-encoded
                // string (list serialization); decode defensively.
                const hits = (res.data?.hits ?? []).map((h: any) => {
                    if (typeof h.linkedfiles === 'string') {
                        try { h.linkedfiles = JSON.parse(h.linkedfiles) } catch { h.linkedfiles = [] }
                    }
                    if (!Array.isArray(h.linkedfiles)) h.linkedfiles = []
                    return h
                })
                setRows(hits)
                setSelected(null)
            })
            .catch(() => active && setError('Failed to load prefetch records.'))
            .finally(() => active && setLoading(false))
        return () => { active = false }
    }, [source.id_source, reload])

    return (
        <Stack spacing={1}>
            {error && <Alert severity="error" onClose={() => setError(null)}>{error}</Alert>}
            <ResizableArea defaultHeight={380} minHeight={160} storageKey="grid-prefetch-height"
                           ariaLabel="Resize the prefetch grid">
                <DataGrid
                    columns={MASTER_COLS}
                    rows={rows}
                    getRowId={(row: any) => row.id ?? `${row.prefetch}-${row.ts}`}
                    loading={loading}
                    onRowClick={(p) => setSelected(p.row)}
                    showToolbar
                    initialState={{
                        sorting: { sortModel: [{ field: 'ts', sort: 'desc' }] },
                        pagination: { paginationModel: { pageSize: 25 } },
                    }}
                    localeText={{ noRowsLabel: taskStatus === 'NOT FOUND'
                        ? 'No data yet — click to launch the analysis'
                        : 'No prefetch records' }}
                    sx={{ height: '100%' }}
                />
            </ResizableArea>
            {selected && (
                <Box>
                    <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
                        <Typography variant="subtitle2">
                            Linked files of “{selected.filename}”
                        </Typography>
                        <Typography variant="caption" color="text.secondary">
                            {Array.isArray(selected.linkedfiles) ? selected.linkedfiles.length : 0} file(s)
                            · run count {selected.runcount}
                        </Typography>
                    </Stack>
                    <DataGrid
                        columns={DETAIL_COLS}
                        rows={(selected.linkedfiles ?? []).map((f: any, i: number) => ({
                            id: `${i}`,
                            ts: selected.ts,
                            linkedfile: f,
                        }))}
                        getRowId={(r: any) => r.id}
                        // NO autoHeight: it disables the virtualized scrolling.
                        // Fixed height with internal scroll instead.
                        sx={{ height: 260 }}
                        hideFooter
                        density="compact"
                        showToolbar
                        slotProps={{ toolbar: { showQuickFilter: true } }}
                    />
                    <Typography variant="caption" color="text.disabled">
                        Timestamp = most recent execution of this prefetch entry; run-by-run
                        timestamps live in the raw record.
                    </Typography>
                </Box>
            )}
        </Stack>
    )
}
