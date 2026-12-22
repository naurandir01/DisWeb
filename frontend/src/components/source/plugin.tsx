// frontend/src/components/source/plugin.tsx
'use client'
import * as React from 'react';
import {
    Button, Card, CardActions, CardContent, Chip, CircularProgress,
    Divider, Stack, Tooltip, Typography,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import ExtensionIcon from '@mui/icons-material/Extension';
import { useNotifications } from '@toolpad/core';
import { artefactAPI } from '../api/api';
import { useTaskStatus } from '../parametre/usetaskstatus';
import type { TaskStatus } from '../parametre/usetaskstatus';

const STATUS_META: Record<string, { color: any; label: string; icon?: React.ReactElement }> = {
    'NOT FOUND': { color: 'default', label: 'Never run' },
    'PENDING': { color: 'info', label: 'Running…' },
    'SUCCESS': { color: 'success', label: 'Completed' },
    'FAILED': { color: 'error', label: 'Failed — retry available' },
};

export default function Plugin(props: any) {
    const source = props.source
    const plugin = props.plugin
    const notification = useNotifications()
    const [isLaunching, setIsLaunching] = React.useState(false)
    const [isRelaunching, setIsRelaunching] = React.useState(false)

    // PHASE 2: push-first status (single fetch at mount, WebSocket events
    // thereafter, 5s polling only while the WS is down)
    const onStatusChangeRef = React.useRef(props.onStatusChange)
    onStatusChangeRef.current = props.onStatusChange

    const { status: pluginStatus, markPending } = useTaskStatus(
        source.id_source, plugin.name,
        { onDataReady: () => onStatusChangeRef.current?.('SUCCESS') },
    )

    // propagate status transitions upward (Plugins dialog counters)
    React.useEffect(() => {
        onStatusChangeRef.current?.(pluginStatus as TaskStatus)
    }, [pluginStatus])

    const run = async () => {
        // Guard: no double-launch while a request is in flight or the task
        // is already queued (previously a second click spawned duplicates)
        if (pluginStatus === 'PENDING' || isLaunching || isRelaunching) return
        if (pluginStatus === 'SUCCESS') return   // already done — relaunch instead
        setIsLaunching(true)
        try {
            await artefactAPI.runSourceArtefactPlugin(source.id_source, plugin.name)
            notification.show('Plugin ' + plugin.name + ' launched', { autoHideDuration: 3000, severity: 'info' })
            markPending()
        } catch {
            notification.show('Failed to launch plugin ' + plugin.name, { autoHideDuration: 3000, severity: 'error' })
        } finally {
            setIsLaunching(false)
        }
    }

    /** Force a fresh run: purge old results + re-dispatch (relaunch endpoint). */
    const relaunch = async () => {
        if (isRelaunching || isLaunching) return
        setIsRelaunching(true)
        try {
            await artefactAPI.relaunchPlugin(source.id_source, plugin.name)
            notification.show('Relaunch of plugin ' + plugin.name + ' started', { autoHideDuration: 3000, severity: 'info' })
            markPending()
        } catch (error: any) {
            const detail = error?.response?.data?.detail
            if (error?.response?.status === 409) {
                notification.show('A run of this plugin is already in progress',
                    { autoHideDuration: 3000, severity: 'warning' })
            } else {
                console.error('Error relaunching plugin ' + plugin.name, error)
                notification.show(detail ?? 'Failed to relaunch plugin ' + plugin.name,
                    { autoHideDuration: 4000, severity: 'error' })
            }
        } finally {
            setIsRelaunching(false)
        }
    }

    const busy = pluginStatus === 'PENDING' || isLaunching || isRelaunching
    const meta = STATUS_META[pluginStatus] ?? STATUS_META['NOT FOUND']

    return (
        <Card variant="outlined" sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
            <CardContent sx={{ pb: 1, flexGrow: 1 }}>
                <Stack direction="row" spacing={1.5} alignItems="center">
                    <ExtensionIcon color="primary" fontSize="small" />
                    <Tooltip title={plugin.name}>
                        <Typography variant="subtitle2" sx={{
                            flexGrow: 1,
                            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                        }}>
                            {plugin.name}
                        </Typography>
                    </Tooltip>
                    <Chip
                        size="small"
                        color={meta.color}
                        icon={busy ? <CircularProgress size={14} /> : meta.icon ?? undefined}
                        label={busy ? 'Running…' : meta.label}
                    />
                </Stack>
                <Tooltip title={plugin.doc ?? ''} placement="top">
                    <Typography
                        variant="caption" color="text.secondary"
                        sx={{
                            display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical',
                            overflow: 'hidden', mt: 1, minHeight: 32,
                        }}
                    >
                        {plugin.doc || 'No description provided by the plugin.'}
                    </Typography>
                </Tooltip>
            </CardContent>
            <Divider />
            <CardActions sx={{ px: 2, py: 1, gap: 1 }}>
                {pluginStatus !== 'SUCCESS' && (
                    <Button
                        variant="contained" size="small"
                        onClick={run}
                        disabled={busy}
                        loading={isLaunching}
                        loadingPosition="start"
                    >
                        {pluginStatus === 'FAILED' ? 'Retry' : 'Run'}
                    </Button>
                )}
                <Tooltip title="Discard existing results and run again">
                    <span>
                        <Button
                            size="small" color="warning" startIcon={<RefreshIcon />}
                            onClick={relaunch}
                            disabled={busy}
                            loading={isRelaunching}
                            loadingPosition="start"
                        >
                            Re-run
                        </Button>
                    </span>
                </Tooltip>
            </CardActions>
        </Card>
    )
}
