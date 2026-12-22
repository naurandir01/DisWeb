// frontend/src/components/source/taskButton.tsx
'use client'
import * as React from 'react';
import {
    Box, Button, Card, CardActions, CardContent, Chip, CircularProgress,
    Divider, Stack, Tooltip, Typography,
} from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import { useNotifications } from '@toolpad/core';
import API from "../api/axios";
import { CheckCircle, Error, NotStarted, HourglassBottom } from '@mui/icons-material';
import { useTaskStatus } from '../parametre/usetaskstatus';

export interface AnalysisDef {
    type: string;        // backend task_type / registry key
    name: string;
    icon: React.ReactNode;
    description: string;
    detail: string;      // tooltip: what exactly gets recomputed/purged
}

const STATUS_META: Record<string, { color: any; label: string; icon?: React.ReactElement }> = {
    'NOT FOUND': { color: 'default', label: 'Never run', icon: <NotStarted /> },
    'PENDING': { color: 'info', label: 'Running…', icon: <HourglassBottom /> },
    'SUCCESS': { color: 'success', label: 'Completed', icon: <CheckCircle /> },
    'FAILED': { color: 'error', label: 'Failed — retry available', icon: <Error /> },
};

export default function TaskButton(props: {
    task: AnalysisDef; id: string; disabledReason?: string;
}) {
    const notification = useNotifications()
    const [isLaunching, setIsLaunching] = React.useState(false)
    const [isRelaunching, setIsRelaunching] = React.useState(false)

    // PHASE 2: push-first status via the shared hook
    const { status: taskStatus, markPending } = useTaskStatus(props.id, props.task.type)

    const executeTask = async () => {
        if (taskStatus === 'PENDING' || taskStatus === 'SUCCESS' || isLaunching) return
        setIsLaunching(true)
        try {
            await API.get('/sources/' + props.id + '/' + props.task.type)
            notification.show('Task "' + props.task.name + '" launched',
                { autoHideDuration: 3000, severity: 'success' })
            markPending()
        } catch (error) {
            console.error('Error starting the task ' + props.task.type, error)
            notification.show('Failed to start task "' + props.task.name + '"',
                { autoHideDuration: 3000, severity: 'error' })
        } finally {
            setIsLaunching(false)
        }
    }

    /** Force a fresh run: purge old results + re-dispatch (POST relaunch). */
    const relaunchTask = async () => {
        if (isRelaunching) return
        setIsRelaunching(true)
        try {
            await API.post('/sources/' + props.id + '/relaunch/' + props.task.type + '/')
            notification.show('Relaunch of "' + props.task.name + '" started',
                { autoHideDuration: 3000, severity: 'info' })
            markPending()
        } catch (error: any) {
            const detail = error?.response?.data?.detail
            if (error?.response?.status === 409) {
                notification.show('A run is already in progress',
                    { autoHideDuration: 3000, severity: 'warning' })
            } else {
                console.error('Error relaunching ' + props.task.type, error)
                notification.show(detail ?? 'Failed to relaunch "' + props.task.name + '"',
                    { autoHideDuration: 4000, severity: 'error' })
            }
        } finally {
            setIsRelaunching(false)
        }
    }

    const busy = taskStatus === 'PENDING' || isLaunching || isRelaunching
    const meta = STATUS_META[taskStatus] ?? STATUS_META['NOT FOUND']
    const blocked = Boolean(props.disabledReason)

    return (
        <Card variant="outlined" sx={{ width: '100%' }}>
            <CardContent sx={{ pb: 1 }}>
                <Stack direction="row" spacing={1.5} alignItems="center">
                    {props.task.icon}
                    <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>
                        {props.task.name}
                    </Typography>
                    <Chip
                        size="small"
                        color={meta.color}
                        icon={busy ? <CircularProgress size={14} /> : meta.icon ?? undefined}
                        label={busy ? 'Running…' : meta.label}
                    />
                </Stack>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                    {props.task.description}
                </Typography>
                <Tooltip title={props.task.detail}>
                    <Typography variant="caption" color="text.disabled" sx={{ display: 'block', mt: 0.5 }}>
                        Re-run discards the previous {props.task.name.toLowerCase()} results for this source.
                    </Typography>
                </Tooltip>
            </CardContent>
            <Divider />
            <CardActions sx={{ px: 2, py: 1, gap: 1 }}>
                {blocked ? (
                    <Tooltip title={props.disabledReason}>
                        <span><Button disabled size="small">Unavailable</Button></span>
                    </Tooltip>
                ) : (
                    <>
                        {/* First run — hidden once SUCCESS (relaunch takes over) */}
                        {taskStatus !== 'SUCCESS' && (
                            <Button
                                variant="contained" size="small"
                                onClick={executeTask}
                                disabled={busy}
                                loading={isLaunching}
                                loadingPosition="start"
                            >
                                {taskStatus === 'FAILED' ? 'Retry' : 'Run'}
                            </Button>
                        )}
                        {/* Re-run — purge + fresh execution (admin/analyst) */}
                        <Tooltip title="Discard existing results and run again">
                            <span>
                                <Button
                                    size="small" color="warning" startIcon={<RefreshIcon />}
                                    onClick={relaunchTask}
                                    disabled={busy}
                                    loading={isRelaunching}
                                    loadingPosition="start"
                                >
                                    Re-run
                                </Button>
                            </span>
                        </Tooltip>
                    </>
                )}
            </CardActions>
        </Card>
    )
}
