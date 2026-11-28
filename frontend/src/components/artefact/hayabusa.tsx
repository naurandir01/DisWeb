// frontend/src/components/artefact/hayabusa.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Chip, Stack, Tooltip, Typography } from '@mui/material';
import { DataGrid, GridColDef, GridFilterModel, GridPaginationModel, GridSortModel } from '@mui/x-data-grid';
import { CheckCircle, Error, NotStarted } from '@mui/icons-material';
import { CircularProgress } from '@mui/material';
import { artefactAPI, taskAPI } from '../api/api';

function ConvertOperator(filterModel: GridFilterModel){
    switch(filterModel.items[0].operator){
        case 'contains':
            return filterModel.items[0].field + ' CONTAINS ' + filterModel.items[0].value;
        case 'doesNotContain':
            return filterModel.items[0].field + ' NOT CONTAINS ' + filterModel.items[0].value;
        case 'equals':
            return filterModel.items[0].field + ' = ' + filterModel.items[0].value;
        case 'doesNotEqual':
            return filterModel.items[0].field + ' != ' + filterModel.items[0].value;
        case 'startsWith':
            return filterModel.items[0].field + ' STARTS WITH ' + filterModel.items[0].value;
        case 'isNotEmpty':
            return filterModel.items[0].field + '  IS NOT EMPTY';
        case 'isEmpty':
            return filterModel.items[0].field + ' IS EMPTY';
        case 'isAnyOf':
            return filterModel.items[0].field + ' IN [' + filterModel.items[0].value + ']';
        default:
            return '';
    }
}

// Hayabusa severity levels (standard sigma mapping)
const LEVEL_COLORS: Record<string, any> = {
    'crit': 'error',
    'critical': 'error',
    'high': 'warning',
    'med': 'info',
    'medium': 'info',
    'low': 'default',
    'info': 'default',
    'debug': 'default',
}

function levelColor(level: any) {
    return LEVEL_COLORS[String(level ?? '').toLowerCase()] ?? 'default'
}

export default function Hayabusa(props: any){
    const source = props.source

    const [taskStatus, setTaskStatus] = React.useState<any>({task_status: 'NOT FOUND'})

    const [paginationModel, setPaginationModel] = React.useState<GridPaginationModel>({page: 0, pageSize: 100})
    const [filterModel, setFilterModel] = React.useState<GridFilterModel>({items: [], quickFilterValues: []})
    const [sortModel, setSortModel] = React.useState<GridSortModel>([{field: 'Timestamp', sort: 'desc'}])

    const defaultfilter = "source = '" + source.id_source + "' AND plugin = 'hayabusa'"

    const [searchQuery, setSearchQuery] = React.useState<any[]>([])
    const [rowCount, setRowCount] = React.useState(-1)
    const [isLoading, setIsLoading] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)

    const columns: GridColDef[] = [
        { field: 'Timestamp', headerName: 'Timestamp', width: 175,
          renderCell: (p: any) => (
              <Tooltip title={p.value ?? ''}><Typography variant="body2" fontFamily="monospace" noWrap>{p.value ?? '-'}</Typography></Tooltip>
          )},
        { field: 'Level', headerName: 'Level', width: 100,
          renderCell: (p: any) => <Chip size="small" variant="outlined" color={levelColor(p.value)} label={p.value ?? '-'}/> },
        { field: 'RuleTitle', headerName: 'Rule Title', flex: 1, minWidth: 260,
          renderCell: (p: any) => (
              <Tooltip title={p.row.RuleTitle ?? ''}>
                  <Typography variant="body2" noWrap>{p.value ?? '-'}</Typography>
              </Tooltip>
          )},
        { field: 'Computer', headerName: 'Computer', width: 140,
          renderCell: (p: any) => <Typography variant="caption" noWrap>{p.value ?? '-'}</Typography> },
        { field: 'EventID', headerName: 'Event ID', width: 90,
          renderCell: (p: any) => <Chip size="small" variant="outlined" label={p.value ?? '-'}/> },
        { field: 'Channel', headerName: 'Channel', width: 160,
          renderCell: (p: any) => <Typography variant="caption" fontFamily="monospace" noWrap>{p.value ?? '-'}</Typography> },
        { field: 'RecordID', headerName: 'Record', width: 85 },
        { field: 'Details', headerName: 'Details', flex: 1, minWidth: 320,
          renderCell: (p: any) => {
              const val = p.value
              if (!val || typeof val !== 'object') return <Typography variant="caption">{String(val ?? '-')}</Typography>
              const text = Object.entries(val).map(([k, v]) => `${k}: ${v}`).join(' · ')
              return (
                  <Tooltip title={<Typography variant="caption" sx={{whiteSpace: 'pre-wrap'}}>{text}</Typography>}>
                      <Typography variant="caption" noWrap sx={{display: 'block'}}>{text || '—'}</Typography>
                  </Tooltip>
              )
          }},
    ]

    // Polling: status was frozen at mount — auto-refresh the grid when the
    // hayabusa analysis completes
    React.useEffect(() => {
        let cancelled = false
        let timer: ReturnType<typeof setTimeout>
        const tick = async () => {
            try {
                const res = await taskAPI.getSourceTask(source.id_source, 'hayabusa')
                if (cancelled) return
                const next = res.data.task_status ?? 'NOT FOUND'
                setTaskStatus({task_status: next})
                if (next === 'PENDING') timer = setTimeout(tick, 5000)
            } catch (e) {
                console.error('Error fetching the hayabusa task', e)
            }
        }
        tick()
        return () => { cancelled = true; clearTimeout(timer) }
    }, [source.id_source])

    // Real debounce + loading + errors
    React.useEffect(() => {
        let active = true
        const timer = setTimeout(() => {
            (async () => {
                setIsLoading(true)
                try {
                    const res = await artefactAPI.getSourceArtefact(source.id_source, 'hayabusa', {
                        params: {
                            filter: filterModel.items.length === 0
                                ? defaultfilter
                                : defaultfilter + ' AND ' + ConvertOperator(filterModel),
                            q: filterModel.quickFilterValues?.[0] ?? '',
                            offset: paginationModel.page * paginationModel.pageSize,
                            limit: paginationModel.pageSize,
                        }
                    })
                    if (!active) return
                    setSearchQuery(res.data.hits)
                    setRowCount(res.data.total)
                    setError(null)
                } catch {
                    if (active) setError('Failed to load the Hayabusa results.')
                } finally {
                    if (active) setIsLoading(false)
                }
            })()
        }, 300)
        return () => { clearTimeout(timer); active = false }
    }, [paginationModel, filterModel, source.id_source])

    const statusBadge = (
        <Tooltip title={
            taskStatus.task_status === 'NOT FOUND' ? 'Hayabusa analysis not started'
            : taskStatus.task_status === 'PENDING' ? 'Hayabusa analysis running…'
            : taskStatus.task_status === 'SUCCESS' ? 'Hayabusa analysis completed'
            : 'Hayabusa analysis failed'
        }>
            <span>
                {taskStatus.task_status === 'NOT FOUND' ?
                    <NotStarted color="primary"/>
                : taskStatus.task_status === 'PENDING' ?
                    <CircularProgress size={22}/>
                : taskStatus.task_status === 'SUCCESS' ?
                    <CheckCircle color="success"/>
                : <Error color="error"/>}
            </span>
        </Tooltip>
    )

    return (
        <Stack direction="row" spacing={1} alignItems="center" sx={{mb: 1}}>
            {statusBadge}
            {rowCount >= 0 && (
                <Typography variant="caption" color="text.secondary">
                    {rowCount.toLocaleString()} findings
                </Typography>
            )}
            {taskStatus.task_status === 'PENDING' && (
                <Chip size="small" color="info" variant="outlined" label="Analysis in progress — results will load automatically"/>
            )}
            <Box sx={{flexGrow: 1, width: '100%'}}>
                {error && <Alert severity="error" sx={{mb: 1}} onClose={() => setError(null)}>{error}</Alert>}
                <Box sx={{width: '100%', height: 780}}>
                    <DataGrid columns={columns} rows={searchQuery}
                        showToolbar
                        getRowHeight={() => 'auto'}
                        loading={isLoading}
                        key={'artefact-data-grid-' + source.id_source + '-hayabusa'}

                        paginationMode='server'
                        paginationModel={paginationModel}
                        onPaginationModelChange={setPaginationModel}
                        rowCount={rowCount}

                        filterMode='server'
                        onFilterModelChange={setFilterModel}
                        filterModel={filterModel}

                        sortingMode="server"
                        onSortModelChange={setSortModel}
                        sortModel={sortModel}
                        localeText={{ noRowsLabel: taskStatus.task_status === 'PENDING'
                            ? 'Hayabusa analysis in progress…'
                            : taskStatus.task_status === 'NOT FOUND'
                            ? 'No data — launch the Hayabusa analysis first'
                            : 'No findings' }}
                    />
                </Box>
            </Box>
        </Stack>
    )
}
