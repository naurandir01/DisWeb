
"use client"
import * as React from 'react';
import {
    Button, Dialog, DialogActions, DialogContent, DialogTitle, Grid, Stack,
    Typography,
} from '@mui/material';
import { DialogProps } from '@toolpad/core/useDialogs';
import TaskButton, { AnalysisDef } from './taskButton';
import BoltIcon from '@mui/icons-material/Bolt';
import TimelineIcon from '@mui/icons-material/Timeline';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import TerminalIcon from '@mui/icons-material/Terminal';
import MemoryIcon from '@mui/icons-material/Memory';

/** Catalog of the three major analyses, rendered as cards.
 *  `type` MUST match the backend task/registry keys (task/registry.py). */
const WINDOWS_ANALYSES: AnalysisDef[] = [
    {
        type: 'hayabusa',
        name: 'Hayabusa',
        icon: <BoltIcon color="primary" />,
        description:
            'Windows event-log triage: detects suspicious activity ' +
            '(lateral movement, credential access, persistence…) with severity levels.',
        detail: 'Parses every event log of the image with the installed Hayabusa rule set.',
    },
    {
        type: 'regf',
        name: 'Registry',
        icon: <AccountTreeIcon color="primary" />,
        description:
            'Extracts Windows registry hives into a browsable tree ' +
            '(autostarts, USB history, executed programs…).',
        detail: 'Walks NTUSER.DAT, SAM, SYSTEM, SOFTWARE hives and stores every key/value.',
    },
    {
        type: 'timeline',
        name: 'Timeline',
        icon: <TimelineIcon color="primary" />,
        description:
            'Unified chronological reconstruction (file-system, registry, ' +
            'execution artefacts) for the investigation graph.',
        detail: 'Builds the correlated event timeline consumed by the timeline view.',
    },
];

const LINUX_ANALYSES: AnalysisDef[] = [
    {
        type: 'timeline',
        name: 'Timeline',
        icon: <TimelineIcon color="primary" />,
        description:
            'Chronological reconstruction from file-system timestamps ' +
            'for the investigation graph.',
        detail: 'Builds the correlated event timeline consumed by the timeline view.',
    },
];

export default function CustomPlugins({ payload, open, onClose }: DialogProps<any>) {
    const srcOs = payload?.src?.row?.source_os
    const isWindows = srcOs === 'windows'
    const analyses = isWindows ? WINDOWS_ANALYSES : LINUX_ANALYSES

    return (
        <Dialog fullWidth maxWidth="sm" open={open} onClose={() => onClose()}>
            <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                {isWindows ? <TerminalIcon /> : <MemoryIcon />}
                Analyses for “{payload?.src?.row?.source_name ?? 'source'}”
            </DialogTitle>
            <DialogContent>
                <Stack spacing={2} sx={{ mt: 1 }}>
                    {!isWindows && (
                        <Grid container direction="column" spacing={2}>
                            {analyses.map((task) => (
                                <TaskButton key={task.type} task={task} id={payload.src.id} />
                            ))}
                            {/* Explicit reason instead of silently hiding
                                the windows-only analyses */}
                            <Typography variant="caption" color="text.disabled">
                                Hayabusa and Registry analysis require a Windows source.
                            </Typography>
                        </Grid>
                    )}
                    {isWindows && (
                        <Grid container direction="column" spacing={2}>
                            {analyses.map((task) => (
                                <TaskButton key={task.type} task={task} id={payload.src.id} />
                            ))}
                        </Grid>
                    )}
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose()}>Close</Button>
            </DialogActions>
        </Dialog>
    )
}
