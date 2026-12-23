'use client'
import * as React from 'react';
import { DataGrid, GridColDef } from '@mui/x-data-grid';
import { Alert, Box, FormControl, InputLabel, MenuItem, Select, Stack, Typography } from '@mui/material';
import { LineChart } from '@mui/x-charts/LineChart';
import { artefactAPI } from '../api/api';
import { ResizableArea } from '../ui/resizablearea';

/**
 * SRU network usage view (sru.network_data plugin): per-application byte
 * send/receive over time. The chart axis order is FIXED UPSTREAM: both
 * series are mapped from the same rows filtered once, instead of three
 * independent useEffect chains that could desync (old code filtered
 * rows three times per app change).
 */
export default function SruNetwork(props: any){
    const source = props.source
    const [rows, setRows] = React.useState<any[]>([])
    const [loading, setLoading] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)
    const [app, setApp] = React.useState('')

    // Same Meili-query bug as prefetch had: getSourceArtefact(id, name,
    // null) sent NO query string — no source/plugin filter, no paging.
    const fetchRows = React.useCallback(() => {
        let active = true
        setLoading(true)
        artefactAPI.getSourceArtefact(source.id_source, 'sru.network_data', {
            params: {
                filter: `source = '${source.id_source}' AND plugin = 'sru.network_data'`,
                offset: 0,
                limit: 1000,
            },
        })
            .then(res => {
                if (!active) return
                setRows(res.data?.hits ?? [])
                setError(null)
            })
            .catch(() => active && setError('Failed to load SRU network records.'))
            .finally(() => active && setLoading(false))
        return () => { active = false }
    }, [source.id_source])

    React.useEffect(() => fetchRows(), [fetchRows])

    const columns: GridColDef[] = React.useMemo(() => {
        if (rows.length === 0) return []
        return Object.keys(rows[0])
            .filter(key => !['domain', 'generated', 'classification', 'version', 'source', 'id'].includes(key))
            .map(key => ({ field: key, headerName: key, flex: 1 }))
    }, [rows])

    // Single derivation from rows+app (one pass) instead of three effects.
    const apps = React.useMemo(
        () => [...new Set(rows.map((r: any) => r.app))], [rows])
    const scoped = React.useMemo(
        () => rows.filter((r: any) => r.app === app),
        [rows, app])
    const xAxsis = React.useMemo(() => scoped.map((r: any) => new Date(r.ts)), [scoped])
    const seriesByteSend = React.useMemo(() => scoped.map((r: any) => r.bytessent), [scoped])
    const seriesByteRcevd = React.useMemo(() => scoped.map((r: any) => r.bytesrecvd), [scoped])

    // Pick the first app once data lands so the chart is populated.
    React.useEffect(() => {
        if (!app && apps.length > 0) setApp(apps[0])
    }, [apps, app])

    return (
        <Stack spacing={1}>
            {error && <Alert severity="error" onClose={() => setError(null)}>{error}</Alert>}
            <ResizableArea defaultHeight={380} minHeight={160} storageKey="grid-srunetwork-height"
                           ariaLabel="Resize the SRU network grid">
                <DataGrid
                    columns={columns}
                    rows={rows}
                    getRowId={(row: any) => row.id}
                    loading={loading}
                    showToolbar
                    slotProps={{ toolbar: { showQuickFilter: true } }}
                    initialState={{
                        pagination: { paginationModel: { pageSize: 25 } },
                        sorting: { sortModel: [{ field: 'ts', sort: 'asc' }] },
                    }}
                    sx={{ height: '100%' }}
                />
            </ResizableArea>
            <FormControl sx={{ mt: 1, minWidth: 220 }}>
                <InputLabel id="select-app">Application</InputLabel>
                <Select
                    labelId="select-app" label="Application"
                    value={app} onChange={(e) => setApp(e.target.value)}
                >
                    {apps.map((a: any) => (
                        // key: MenuItem identities were unstable before
                        <MenuItem key={a} value={a}>{a}</MenuItem>
                    ))}
                </Select>
            </FormControl>
            {/* Responsive chart: width was hardcoded 2000px (horizontal
                scrollbar on every screen) — Box 100% + fixed height. */}
            <Box sx={{ width: '100%' }}>
                <LineChart
                    xAxis={[{ data: xAxsis, scaleType: 'utc', label: 'Time' }]}
                    series={[
                        { data: seriesByteSend, label: 'Bytes sent', color: '#4e79a7' },
                        { data: seriesByteRcevd, label: 'Bytes received', color: '#e15759' },
                    ]}
                    height={280}
                    slotProps={{ noDataOverlay: { message: 'Select an application' } }}
                />
                {apps.length === 0 && (
                    <Typography variant="caption" color="text.disabled">
                        No application recorded yet — run the sru.network_data analysis.
                    </Typography>
                )}
            </Box>
        </Stack>
    )
}
