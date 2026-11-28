// frontend/src/components/artefact/registry.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Card, CardContent, CardHeader, Chip, CircularProgress, Dialog, DialogContent, DialogProps, DialogTitle, Grid, IconButton, LinearProgress, Stack, Tooltip, Typography } from '@mui/material';
import { SimpleTreeView, TreeItem } from '@mui/x-tree-view';
import { useDialogs } from '@toolpad/core';
import { DataGrid, GridColDef } from '@mui/x-data-grid';
import { Folder, FolderOpen, Search } from '@mui/icons-material';
import RegistrySearch from './registrysearch';
import { artefactAPI } from '../api/api';

function AlertIcon() {
    return <Typography color="error" fontSize="0.9rem">!</Typography>
}

function RegistryTreeView(props: any){
    // Controlled expansion: the parent owns `expandedItems` and the set of
    // loaded paths; each node just renders (real children, or a placeholder
    // while loading, or a dummy leaf to show the expand chevron).
    const { item, src, expanded, loadedPaths, childMap } = props
    const isLoading = loadedPaths.has(`${item.path}::loading`)
    const isLoaded = loadedPaths.has(item.path)
    const childs = childMap[item.path] || []
    const isOpen = expanded.includes(item.path)

    return (
        <TreeItem
            itemId={item.path}
            label={
                <Stack direction="row" spacing={1} alignItems="center" sx={{py: 0.25}}>
                    {isOpen && isLoaded
                        ? <FolderOpen fontSize="small" color="primary"/>
                        : <Folder fontSize="small" color="primary"/>}
                    <Typography variant="body2" fontFamily="monospace">{item.name}</Typography>
                    {isLoading && <CircularProgress size={12} sx={{ml: 0.5}}/>}
                    {isLoaded && !isLoading && childs.length > 0 && (
                        <Chip size="small" variant="outlined" label={childs.length} sx={{height: 18, fontSize: '0.7rem'}}/>
                    )}
                    {isLoaded && !isLoading && childs.length === 0 && (
                        <Tooltip title="No subkeys"><Typography variant="caption" color="text.disabled">∅</Typography></Tooltip>
                    )}
                </Stack>
            }
        >
            {isLoaded
                ? childs
                    .slice()
                    .sort((a: any, b: any) => a.name.localeCompare(b.name, undefined, {sensitivity: 'base'}))
                    .map((child: any) => (
                        <RegistryTreeView
                            key={child.path}
                            item={child}
                            src={src}
                            expanded={expanded}
                            loadedPaths={loadedPaths}
                            childMap={childMap}
                        />
                    ))
                : (
                    // Placeholder child: without it, MUI renders NO expand
                    // chevron on a childless TreeItem, making lazy loading
                    // impossible (the node could never be expanded).
                    <TreeItem itemId={`${item.path}::placeholder`} disabled sx={{display: 'none'}}/>
                  )}
        </TreeItem>
    )
}

export default function Registry(props: any){
    const source = props.source
    const dialog = useDialogs()

    function RegistrySearchDialog({open, onClose = () => {}}: DialogProps){
        return (
            <Dialog fullWidth open={open} onClose={() => onClose({}, 'backdropClick')} maxWidth={'xl'}>
                <DialogTitle>Search in registry</DialogTitle>
                <DialogContent>
                    <RegistrySearch source={source}/>
                </DialogContent>
            </Dialog>
        )
    }

    const searchRegistry = RegistrySearchDialog

    const [rows, setRows] = React.useState<any[]>([])
    const [loading, setLoading] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)

    const [selectedPath, setSelectedPath] = React.useState<string | null>(null)

    // Lazy loading state (owned here, threaded down to nodes):
    // - expanded: controlled expansion (MUI SimpleTreeView expandedItems)
    // - loadedPaths: paths whose children have been fetched (plus a
    //   "::loading" marker while a fetch is in flight)
    // - childMap: path -> children array
    const [expanded, setExpanded] = React.useState<string[]>([])
    const [loadedPaths, setLoadedPaths] = React.useState<Set<string>>(new Set())
    const [childMap, setChildMap] = React.useState<Record<string, any[]>>({})

    const loadChildren = React.useCallback(async (path: string) => {
        // Mark in flight
        setLoadedPaths(prev => new Set(prev).add(`${path}::loading`))
        try {
            const res = await artefactAPI.getSourceRegistryKeys(source.id_source, {params: {path}})
            setChildMap(prev => ({...prev, [path]: res.data}))
            setLoadedPaths(prev => {
                const next = new Set(prev)
                next.delete(`${path}::loading`)
                next.add(path)
                return next
            })
        } catch {
            setLoadedPaths(prev => {
                const next = new Set(prev)
                next.delete(`${path}::loading`)
                return next
            })
            setError(`Failed to load the subkeys of ${path}.`)
        }
    }, [source.id_source])

    // Expansion handler: when a node is expanded and not yet loaded, fetch.
    const handleExpansionToggle = (e: any, nodeId: string, isOpen: boolean) => {
        if (!isOpen) return
        setExpanded(prev => prev.includes(nodeId) ? prev : [...prev, nodeId])
        if (!nodeId.endsWith('::placeholder') && !loadedPaths.has(nodeId)) {
            loadChildren(nodeId)
        }
    }

    const registry_column: GridColDef[] = [
        { field: 'name', headerName: 'Name', flex: 1, minWidth: 220,
          renderCell: (p: any) => (
              <Tooltip title={p.value ?? ''}>
                  <Typography variant="body2" fontFamily="monospace" noWrap>{p.value ?? '-'}</Typography>
              </Tooltip>
          )},
        { field: 'value', headerName: 'Value', flex: 2, minWidth: 300,
          renderCell: (p: any) => (
              <Tooltip title={p.value ?? ''}>
                  <Typography variant="body2" sx={{wordBreak: 'break-all'}}>{p.value === null ? '—' : String(p.value)}</Typography>
              </Tooltip>
          )},
        { field: 'type', headerName: 'Type', width: 120,
          renderCell: (p: any) => p.value ? <Chip size="small" variant="outlined" label={p.value}/> : <Typography variant="caption">—</Typography> },
        { field: 'ts', headerName: 'Last write', width: 180,
          renderCell: (p: any) => {
              if (!p.value) return <Typography variant="caption">—</Typography>
              const d = new Date(p.value)
              return (
                  <Tooltip title={d.toISOString()}>
                      <Typography variant="body2" fontFamily="monospace" noWrap>
                          {d.toLocaleString()}
                      </Typography>
                  </Tooltip>
              )
          }},
    ]

    const handleItemSelection = async (event: React.SyntheticEvent | null, itemId: string, isSelected: boolean) => {
        setSelectedPath(itemId)
        setLoading(true)
        try {
            const res = await artefactAPI.getSourceRegistryValues(source.id_source, {params: {path: itemId}})
            setRows(res.data)
            setError(null)
        } catch {
            setError(`Failed to load the values of ${itemId}.`)
        } finally {
            setLoading(false)
        }
    }

    return (
        <Box sx={{width: '100%'}}>
            <Card variant="outlined">
                <CardHeader
                    action={
                        <IconButton onClick={() => dialog.open(searchRegistry)} aria-label="search registry">
                            <Search/>
                        </IconButton>
                    }
                    title="Registry"
                    subheader={selectedPath
                        ? <Typography variant="caption" fontFamily="monospace" color="text.secondary">{selectedPath}</Typography>
                        : <Typography variant="caption" color="text.secondary">Expand a hive and click a key to view its values</Typography>}
                />
                <CardContent>
                    {error && <Alert severity="error" sx={{mb: 1}} onClose={() => setError(null)}>{error}</Alert>}
                    <Grid container spacing={1}>
                        <Grid size={3}>
                            <Box sx={{overflowY: 'auto', overflowX: 'auto', maxHeight: '78vh', pr: 0.5}}>
                                <SimpleTreeView
                                    sx={{marginTop: 1.5}}
                                    expandedItems={expanded}
                                    onExpandedItemsChange={(e: any, newExpanded: string[]) => {
                                        // Detect newly opened nodes
                                        newExpanded.forEach(id => {
                                            if (!expanded.includes(id)
                                                    && !id.endsWith('::placeholder')
                                                    && !loadedPaths.has(id)) {
                                                loadChildren(id)
                                            }
                                        })
                                        setExpanded(newExpanded)
                                    }}
                                    onItemSelectionToggle={handleItemSelection}
                                >
                                    <RegistryTreeView
                                        item={{path: 'HKEY_LOCAL_MACHINE', name: 'HKEY_LOCAL_MACHINE', id: 'HKEY_LOCAL_MACHINE'}}
                                        src={source}
                                        expanded={expanded}
                                        loadedPaths={loadedPaths}
                                        childMap={childMap}
                                    />
                                    <RegistryTreeView
                                        item={{path: 'HKEY_USERS', name: 'HKEY_USERS', id: 'HKEY_USERS'}}
                                        src={source}
                                        expanded={expanded}
                                        loadedPaths={loadedPaths}
                                        childMap={childMap}
                                    />
                                </SimpleTreeView>
                            </Box>
                        </Grid>
                        <Grid size={9}>
                            <Box sx={{height: '78vh'}}>
                                {loading && <LinearProgress sx={{mb: 1}}/>}
                                <DataGrid
                                    rows={rows}
                                    columns={registry_column}
                                    loading={loading}
                                    showToolbar
                                    getRowId={(row: any) => `${row.name}-${row.ts ?? ''}`}
                                    slotProps={{toolbar: {showQuickFilter: true}}}
                                    localeText={{noRowsLabel: selectedPath
                                        ? 'No value under this key'
                                        : 'Select a registry key on the left'}}
                                />
                            </Box>
                        </Grid>
                    </Grid>
                </CardContent>
            </Card>
        </Box>
    )
}
