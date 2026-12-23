// frontend/src/components/source/plugins.tsx
'use client'
import * as React from 'react';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Grid, Stack, TextField, Typography } from '@mui/material';
import { DialogProps } from '@toolpad/core/useDialogs';
import Plugin from './plugin';
import { useSessionStorageState, useNotifications } from '@toolpad/core';
import { artefactAPI } from '../api/api';
import { taxonomyFor, classifyPlugin, OTHER_CATEGORY, type CategoryDef } from './pluginTaxonomy';
import LanIcon from '@mui/icons-material/Lan';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import FolderIcon from '@mui/icons-material/Folder';
import PersonIcon from '@mui/icons-material/Person';
import LanguageIcon from '@mui/icons-material/Language';
import KeyIcon from '@mui/icons-material/Key';
import SecurityIcon from '@mui/icons-material/Security';
import MemoryIcon from '@mui/icons-material/Memory';
import Inventory2Icon from '@mui/icons-material/Inventory2';
import HelpOutlineIcon from '@mui/icons-material/HelpOutline';

/** Icons per category id — kept here so pluginTaxonomy.ts stays a pure,
 *  testable module with no MUI dependency. */
const CATEGORY_ICONS: Record<string, React.ReactNode> = {
    network: <LanIcon />,
    execution: <PlayArrowIcon />,
    registry: <AccountTreeIcon />,
    files: <FolderIcon />,
    user_activity: <PersonIcon />,
    browser: <LanguageIcon />,
    credentials: <KeyIcon />,
    malware: <SecurityIcon />,
    system: <MemoryIcon />,
    packages: <Inventory2Icon />,
    crypto: <KeyIcon />,
    applications: <Inventory2Icon />,
    other: <HelpOutlineIcon />,
};

const plugins_not_to_show_list = [
    'mft.timeline','yara','mft','activity','os','ips','hostname','version','architecture','mft.records',
    'example_yield','example_none','example_record','example','loaders','plugins',
    'timezone','language','ntversion','domain','keys','pathenvironment','qfind','_dpapi_keyprovider_keychain.keys',
    '_dpapi_keyprovider_lsa_defaultpassword.keys','_dpapi_keyprovider_credhist.keys','_dpapi_keyprovider_empty.keys','regf','walkfs'
]

// FIX: JSON.parse(sessionStorage) crashed the dialog if the stored value
// was corrupt — parsed once, defensively, instead of 3 times inline.
function useSourceFromSession(idSource: string){
    const [listSources] = useSessionStorageState('listsources', '[]')
    return React.useMemo(() => {
        try {
            return (JSON.parse(listSources || '[]') as any[])
                .find((src: any) => src.id_source === idSource) ?? null
        } catch {
            return null
        }
    }, [listSources, idSource])
}

export default function Plugins({payload, open, onClose}: DialogProps<any>){
    const source = useSourceFromSession(payload?.src?.row?.id_source)
    const notification = useNotifications()

    // Track statuses reported by each Plugin child → live RUN ALL feedback
    const [statuses, setStatuses] = React.useState<Record<string, string>>({})
    const [runningAll, setRunningAll] = React.useState(false)

    const visiblePlugins: any[] = React.useMemo(() => {
        if (!source || !Array.isArray(source.source_plugins)) return []
        return source.source_plugins
            .filter((plugin: any) => !plugins_not_to_show_list.includes(plugin.name))
            // FIX: 'sensivity' typo → 'sensitivity'
            .sort((a: any, b: any) => a.name.localeCompare(b.name, undefined, {sensitivity: 'base'}))
    }, [source])

    const handleStatusChange = React.useCallback((pluginName: string, status: string) => {
        setStatuses(prev => ({...prev, [pluginName]: status}))
    }, [])

    const counts = React.useMemo(() => {
        const c = {done: 0, failed: 0, pending: 0, todo: 0}
        visiblePlugins.forEach(p => {
            const s = statuses[p.name] ?? 'NOT FOUND'
            if (s === 'SUCCESS') c.done++
            else if (s === 'FAILED') c.failed++
            else if (s === 'PENDING') c.pending++
            else c.todo++
        })
        return c
    }, [visiblePlugins, statuses])

    // FIX: RUN ALL previously fired every request without awaiting anything
    // and showed a blind notification. Now: Promise.allSettled,
    // per-plugin error counting, honest summary, guard against double-click.
    // Shared by RUN ALL and per-category "Run all in category".
    const runMany = async (toRun: any[], label: string) => {
        if (toRun.length === 0) {
            notification.show(`All ${label} have already been run`, {autoHideDuration: 3000, severity: 'info'})
            return
        }
        setRunningAll(true)
        try {
            const results = await Promise.allSettled(
                toRun.map(p => artefactAPI.runSourceArtefactPlugin(source.id_source, p.name))
            )
            const ok = results.filter(r => r.status === 'fulfilled').length
            const ko = results.length - ok
            results.forEach((r, i) => {
                if (r.status === 'fulfilled') handleStatusChange(toRun[i].name, 'PENDING')
            })
            if (ko === 0) {
                notification.show(`${ok} ${label} launched`, {autoHideDuration: 3000, severity: 'success'})
            } else {
                notification.show(`${ok} ${label} launched, ${ko} failed`, {autoHideDuration: 5000, severity: 'warning'})
            }
        } finally {
            setRunningAll(false)
        }
    }

    const onClickAllRun = () => runMany(
        visiblePlugins.filter(p => (statuses[p.name] ?? 'NOT FOUND') === 'NOT FOUND'),
        'plugins')

    // Per-category launch: same semantics as RUN ALL, scoped to the bucket.
    // Per-category busy flag so two sections can be fired independently.
    const [runningCat, setRunningCat] = React.useState<string | null>(null)
    const onClickCategoryRun = (catId: string, plugins: any[]) => async () => {
        const toRun = plugins.filter(p => (statuses[p.name] ?? 'NOT FOUND') === 'NOT FOUND')
        if (runningCat || runningAll) return
        setRunningCat(catId)
        try {
            await runMany(toRun, `${catId} plugins`)
        } finally {
            setRunningCat(null)
        }
    }

    // TAXONOMY: group the plugins by OS-aware category (network, execution,
    // registry…). "Other" always renders last so nothing is hidden.
    const grouped = React.useMemo(() => {
        const taxonomy = taxonomyFor(source?.source_os)
        const buckets = new Map<string, { cat: CategoryDef | typeof OTHER_CATEGORY; plugins: any[] }>()
        visiblePlugins.forEach(p => {
            const catId = classifyPlugin(p, taxonomy)
            const cat = catId === 'other' ? OTHER_CATEGORY : taxonomy[catId]
            if (!buckets.has(catId)) buckets.set(catId, { cat, plugins: [] })
            buckets.get(catId)!.plugins.push(p)
        })
        const ordered = [...buckets.entries()].sort(([, a], [, b]) =>
            a.cat.label.localeCompare(b.cat.label))
        // force "Other" last
        ordered.sort(([ida], [idb]) =>
            Number(ida === 'other') - Number(idb === 'other'))
        return ordered.map(([, v]) => v)
    }, [visiblePlugins, source?.source_os])

    // SEARCH: filter buckets by name OR doc excerpt, case-insensitive.
    const [query, setQuery] = React.useState('')
    const filtered = React.useMemo(() => {
        const q = query.trim().toLowerCase()
        if (!q) return grouped
        return grouped
            .map(({ cat, plugins }) => ({
                cat,
                plugins: plugins.filter(p =>
                    p.name.toLowerCase().includes(q)
                    || (p.doc ?? '').toLowerCase().includes(q)),
            }))
            .filter(g => g.plugins.length > 0)
    }, [grouped, query])

    React.useEffect(() => { if (!open) setQuery('') }, [open])

  return(
    <Dialog fullWidth open={open} onClose={() => onClose()} maxWidth='xl'>
      <DialogTitle>
        <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
            <Typography variant="h6">Plugins — {source?.source_name ?? 'unknown source'}</Typography>
            <Chip size="small" color="success" variant="outlined" label={`${counts.done} done`}/>
            <Chip size="small" color="warning" variant="outlined" label={`${counts.pending} running`}/>
            <Chip size="small" color="error" variant="outlined" label={`${counts.failed} failed`}/>
            <Chip size="small" variant="outlined" label={`${counts.todo} not run`}/>
        </Stack>
      </DialogTitle>
      <DialogContent>
        {!source
            ? <Alert severity="warning">Source not found in the current session. Re-open the sources page.</Alert>
            : <>
                <TextField
                    fullWidth size="small" autoFocus
                    placeholder="Search a plugin by name or description…"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    sx={{ mb: 2 }}
                />
                {query && filtered.length === 0 && (
                    <Typography color="text.secondary" sx={{ py: 2 }}>
                        No plugin matches “{query}”.
                    </Typography>
                )}
                {filtered.map(({ cat, plugins }) => (
                <Box key={cat.id} sx={{ mb: 3 }}>
                    <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
                        {CATEGORY_ICONS[cat.id] ?? CATEGORY_ICONS.other}
                        <Typography variant="subtitle1" fontWeight={600}>{cat.label}</Typography>
                        <Chip size="small" variant="outlined" label={plugins.length} />
                        {plugins.some(p => (statuses[p.name] ?? 'NOT FOUND') === 'NOT FOUND') && (
                            <Button
                                size="small" variant="outlined"
                                startIcon={<PlayArrowIcon />}
                                disabled={runningAll || runningCat !== null}
                                loading={runningCat === cat.id}
                                loadingPosition="start"
                                onClick={onClickCategoryRun(cat.id, plugins)}
                            >
                                Run category
                            </Button>
                        )}
                    </Stack>
                    <Grid container rowSpacing={1} columnSpacing={{ xs: 1, sm: 2, md: 3 }}>
                        {plugins.map((plugin: any) => (
                            <Grid size={{ xs: 12, sm: 6, md: 4 }} key={plugin.name}>
                                <Plugin source={source} plugin={plugin}
                                        onStatusChange={(s: string) => handleStatusChange(plugin.name, s)}/>
                            </Grid>
                        ))}
                    </Grid>
                </Box>
            ))
            }
            </>
        }
      </DialogContent>
      <DialogActions>
        <Button onClick={onClickAllRun} disabled={runningAll || !source}>
            {runningAll ? 'Launching…' : 'RUN ALL'}
        </Button>
        <Button onClick={() => onClose()}>Close</Button>
      </DialogActions>
    </Dialog>
  )
}
