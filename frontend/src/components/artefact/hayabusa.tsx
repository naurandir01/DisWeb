// frontend/src/components/artefact/hayabusa.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Card, CardContent, CardHeader, Chip, Grid, Stack, Tooltip, Typography } from '@mui/material';
import { DataGrid, GridColDef, GridFilterModel, GridPaginationModel, GridSortModel, GridToolbarColumnsButton, GridToolbarContainer, GridToolbarDensitySelector, GridToolbarExport, GridToolbarFilterButton, GridToolbarQuickFilter } from '@mui/x-data-grid';
import { CheckCircle, Error, NotStarted } from '@mui/icons-material';
import { CircularProgress } from '@mui/material';
import { artefactAPI } from '../api/api';
import { useTaskStatus } from '../parametre/usetaskstatus';
import { useUserMap, renderSid } from './useUserMap';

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
    const userMap = useUserMap(source?.id_source)
    const [selectedRow, setSelectedRow] = React.useState<any>({});

    // PHASE 2: push-first status via the shared hook — no polling loop while
    // the WebSocket is up; the grid reloads when the analysis completes.
    const [reloadDataTick, setReloadDataTick] = React.useState(0)
    const { status: taskStatus } = useTaskStatus(source.id_source, 'hayabusa', {
        onDataReady: () => setReloadDataTick(t => t + 1),
    })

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
              if (!val || typeof val !== 'object') return <Typography variant="caption">{renderSid(userMap, val ?? '-')}</Typography>
              const text = Object.entries(val)
                  .map(([k, v]) => `${k}: ${renderSid(userMap, v)}`)
                  .join(' · ')
              return (
                  <Tooltip title={<Typography variant="caption" sx={{whiteSpace: 'pre-wrap'}}>{text}</Typography>}>
                      <Typography variant="caption" noWrap sx={{display: 'block'}}>{text || '—'}</Typography>
                  </Tooltip>
              )
          }},
    ]

    // Real debounce + loading + errors; re-runs when the analysis completes
    // (reloadDataTick bumped by the WebSocket-driven task status)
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
    }, [paginationModel, filterModel, source.id_source, reloadDataTick])

    const statusBadge = (
        <Tooltip title={
            taskStatus === 'NOT FOUND' ? 'Hayabusa analysis not started'
            : taskStatus === 'PENDING' ? 'Hayabusa analysis running…'
            : taskStatus === 'SUCCESS' ? 'Hayabusa analysis completed'
            : 'Hayabusa analysis failed'
        }>
            <span>
                {taskStatus === 'NOT FOUND' ?
                    <NotStarted color="primary"/>
                : taskStatus === 'PENDING' ?
                    <CircularProgress size={22}/>
                : taskStatus === 'SUCCESS' ?
                    <CheckCircle color="success"/>
                : <Error color="error"/>}
            </span>
        </Tooltip>
    )

    // Findings summary placed in the DataGrid toolbar (top bar), on the same
    // row as the built-in columns / filters / density controls and quick search.
    const toolbar = () => (
        <GridToolbarContainer sx={{gap: 1, py: 0.5, px: 2, flexWrap: 'wrap'}}>
            {statusBadge}
            <Typography variant="subtitle2" fontWeight="bold">
                Hayabusa findings
            </Typography>
            <Chip
                size="small" variant="outlined" color="primary"
                label={rowCount >= 0 ? `${rowCount.toLocaleString()} finding(s)` : '—'}
            />
            {taskStatus === 'PENDING' && (
                <Chip size="small" color="info" variant="outlined"
                      label="Analysis in progress — results will load automatically"/>
            )}
            {error && (
                <Alert severity="error" onClose={() => setError(null)} sx={{py: 0}}>
                    Failed to load the Hayabusa results.
                </Alert>
            )}
            <Box sx={{flexGrow: 1}} />
            <GridToolbarFilterButton />
            <GridToolbarColumnsButton />
            <GridToolbarDensitySelector />
            <GridToolbarExport />
            <GridToolbarQuickFilter />
        </GridToolbarContainer>
    )

    // Fields displayed in their own grid columns or known bookkeeping keys —
    // everything else is extra information, shown in the ExtraFieldInfo card.
    const notToDisplay = ['id', 'domain', 'source', 'case', 'plugin', 'generated', 'classification',
        'Timestamp', 'Level', 'RuleTitle', 'Computer', 'EventID', 'Channel', 'RecordID']

    const detailsKeys = Object.keys(selectedRow).filter(k => !notToDisplay.includes(k))

    // Human-readable label for a raw JSON field name
    // (e.g. 'RuleTitle' -> 'Rule Title', 'EventTemplateId' -> 'Event Template Id')
    const FIELD_LABELS: Record<string, string> = {
        'RuleTitle': 'Rule Title',
        'RuleName': 'Rule Name',
        'EventID': 'Event ID',
        'RecordID': 'Record ID',
        'EventTemplateId': 'Event Template ID',
        'ExtraFieldInfo': 'Extra Field Info',
        'MitigationTargets': 'Mitigation Targets',
        'MITRETactics': 'MITRE Tactics',
        'MITRETags': 'MITRE Tags',
        'CreationDate': 'Creation Date',
        'SrcIP': 'Source IP',
        'DstIP': 'Destination IP',
    }
    function fieldLabel(key: string) {
        return FIELD_LABELS[key]
            ?? key
                // snake_case and camelCase -> spaced words, ALLCAPS kept
                .replace(/_/g, ' ')
                .replace(/([a-z])([A-Z])/g, '$1 $2')
                .replace(/^\w/, c => c.toUpperCase())
    }

    // Flatten an arbitrary value into readable text: objects/arrays become
    // "key: value" lines instead of raw JSON, primitives stay untouched.
    function humanValue(value: any, indent = 0): string {
        if (value === null || value === undefined || value === '') return '—'
        if (Array.isArray(value)) {
            if (value.length === 0) return '—'
            return value.map(v => humanValue(v, indent)).filter(v => v !== '—').join(', ') || '—'
        }
        if (typeof value === 'object') {
            const entries = Object.entries(value)
            if (entries.length === 0) return '—'
            const pad = ' '.repeat(indent * 2 + 2)
            return entries
                .filter(([, v]) => v !== null && v !== undefined && v !== '')
                .map(([k, v]) => {
                    const label = fieldLabel(k)
                    if (v !== null && typeof v === 'object')
                        return `${label}:\n${pad}${humanValue(v, indent + 1)}`
                    return `${label}: ${humanValue(v, indent)}`
                })
                .join('\n') || '—'
        }
        return renderSid(userMap, String(value))
    }

    return (
        <Card sx={{ height: 1100, width: 'inherit' }}>
            <CardContent sx={{pt: 1}}>
                {error && <Alert severity="error" sx={{mb: 1}} onClose={() => setError(null)}>{error}</Alert>}
                <Grid container spacing={2} sx={{justifyContent: "flex-start", alignItems: "flex-start"}}>
                    <Grid size={6}>
                        <Box sx={{height: 900}}>
                            <DataGrid columns={columns} rows={searchQuery}
                                showToolbar
                                slots={{toolbar: toolbar}}
                                getRowHeight={() => 'auto'}
                                loading={isLoading}
                                onRowClick={(params: any) => setSelectedRow(params.row)}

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
                                localeText={{ noRowsLabel: taskStatus === 'PENDING'
                                    ? 'Hayabusa analysis in progress…'
                                    : taskStatus === 'NOT FOUND'
                                    ? 'No data — launch the Hayabusa analysis first'
                                    : 'No findings' }}
                            />
                        </Box>
                    </Grid>
                    <Grid size={6}>
                        <Stack spacing={2}>
                            <Card variant="outlined" sx={{width: '100%', maxHeight: 420, display: 'flex', flexDirection: 'column'}}>
                                <CardHeader
                                    title="Finding Details"
                                    sx={{flexShrink: 0}}
                                    subheader={selectedRow.RuleTitle !== undefined
                                        ? <Stack direction="row" spacing={1} alignItems="center" sx={{mt: 0.5}}>
                                            <Chip size="small" color={levelColor(selectedRow.Level)}
                                                  variant="outlined"
                                                  label={`Level ${selectedRow.Level ?? '-'}`}/>
                                            <Chip size="small" variant="outlined"
                                                  label={`ID ${selectedRow.EventID ?? '-'}`}/>
                                          </Stack>
                                        : undefined}/>
                                <CardContent sx={{overflowY: 'auto', minHeight: 0}}>
                                    {Object.keys(selectedRow).length === 0 ? (
                                        <Typography variant="body2" color="text.secondary">
                                            Click a finding in the grid to inspect its complete record.
                                        </Typography>
                                    ) : (
                                        <Stack spacing={0.75}>
                                            {['Timestamp', 'Computer', 'Channel', 'RecordID'].map((key: string) => (
                                                <Stack key={key} direction="row" spacing={1}
                                                       sx={{ minHeight: 28, borderBottom: '1px dashed rgba(0,0,0,0.08)' }}>
                                                    <Typography variant="caption" color="text.secondary"
                                                                fontFamily="monospace" sx={{ minWidth: 160 }}>
                                                        {key}
                                                    </Typography>
                                                      <Typography variant="body2" sx={{ wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>
                                                          {humanValue(selectedRow[key])}
                                                      </Typography>
                                                </Stack>
                                            ))}
                                        </Stack>
                                    )}
                                </CardContent>
                            </Card>
                            <Card variant="outlined" sx={{width: '100%', maxHeight: 420, display: 'flex', flexDirection: 'column'}}>
                                <CardHeader title="Extra Field Info" sx={{flexShrink: 0}}/>
                                <CardContent sx={{overflowY: 'auto', minHeight: 0}}>
                                    {Object.keys(selectedRow).length === 0 || detailsKeys.length === 0 ? (
                                        <Typography variant="body2" color="text.secondary">
                                            {Object.keys(selectedRow).length === 0
                                                ? 'Select a finding to see its additional fields.'
                                                : 'No additional fields for this finding.'}
                                        </Typography>
                                    ) : (
                                        <Stack spacing={0.75}>
                                            {detailsKeys.map((key: string) => (
                                                <Stack key={key} direction="row" spacing={1}
                                                       sx={{ minHeight: 28, borderBottom: '1px dashed rgba(0,0,0,0.08)' }}>
                                                    <Typography variant="caption" color="text.secondary"
                                                                fontFamily="monospace" sx={{ minWidth: 160 }}>
                                                        {fieldLabel(key)}
                                                    </Typography>
                                                    <Typography variant="body2" sx={{ wordBreak: 'break-all', whiteSpace: 'pre-wrap' }}>
                                                        {humanValue(selectedRow[key])}
                                                    </Typography>
                                                </Stack>
                                            ))}
                                        </Stack>
                                    )}
                                </CardContent>
                            </Card>
                        </Stack>
                    </Grid>
                </Grid>
            </CardContent>
        </Card>
    )
}
