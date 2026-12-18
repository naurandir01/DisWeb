// frontend/src/components/case/stixexport.tsx
'use client'
import * as React from 'react';
import {
    Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
    DialogTitle, Divider, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from '@mui/material';
import { IosShare } from '@mui/icons-material';
import DownloadIcon from '@mui/icons-material/Download';
import DeleteIcon from '@mui/icons-material/Delete';
import { useDialogs, useNotifications } from '@toolpad/core';
import { caseAPI, stixAPI } from '../api/api';
import useIsAdmin from '../api/useIsAdmin';
import type { CaseEntry, SourceEntry } from '../api/stixtypes';

// ---- STIX 2.1 export dialog ---------------------------------------------------
// Downloads a snapshot bundle; the backend persists every export (StixExport)
// and audits it — this dialog surfaces that traceability to the analyst.

export interface StixExportDialogProps {
    caseId: string;
    caseName: string;
    open: boolean;
    onClose: () => void;
}

export default function StixExportDialog({ caseId, caseName, open, onClose }: StixExportDialogProps) {
    const [exporting, setExporting] = React.useState(false);
    const [loadingHistory, setLoadingHistory] = React.useState(false);
    const [history, setHistory] = React.useState<any[] | null>(null);
    const [error, setError] = React.useState<string | null>(null);
    const dialogs = useDialogs();
    const notifications = useNotifications();
    const [isAdmin] = useIsAdmin();

    // Admin-only purge of an export snapshot — needed when exports are the
    // last blockers of a case deletion. Audited server-side (STIX_EXPORT_DELETE).
    const handlePurge = async (idExport: string) => {
        const confirmed = await dialogs.confirm(
            'Purge this STIX export snapshot? The downloaded file is unaffected, '
            + 'but the platform record protecting this case will be destroyed. '
            + 'This action is traced in the audit trail.',
            { title: 'Purge STIX export', severity: 'warning', okText: 'Purge', cancelText: 'Cancel' }
        );
        if (!confirmed) return;
        try {
            await stixAPI.deleteExport(idExport);
            notifications.show('STIX export purged', { autoHideDuration: 3000, severity: 'success' });
            loadHistory();
        } catch (e: any) {
            notifications.show(
                e?.response?.status === 403
                    ? 'Only administrators can purge STIX exports'
                    : 'Failed to purge the STIX export',
                { autoHideDuration: 4000, severity: 'error' });
        }
    };

    const loadHistory = React.useCallback(async () => {
        setLoadingHistory(true); setError(null);
        try {
            const res = await stixAPI.listExports();
            // keep only this case's exports, newest first
            setHistory((res.data ?? []).filter((e: any) => e.export_case__case_name === caseName));
        } catch {
            setError('Failed to load the export history.');
        } finally {
            setLoadingHistory(false);
        }
    }, [caseName]);

    React.useEffect(() => { if (open) loadHistory(); }, [open, loadHistory]);

    // Export: blob download triggered via an anchor — keeps the file name
    // proposed by the backend (<case>_stix2.json, Content-Disposition).
    const handleExport = async () => {
        setExporting(true); setError(null);
        try {
            const res = await stixAPI.exportCaseBundle(caseId);
            const url = window.URL.createObjectURL(new Blob([res.data]));
            const a = document.createElement('a');
            a.href = url;
            a.download = `${caseName.replace(/\s+/g, '_')}_stix2.json`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);
            loadHistory();
        } catch {
            setError('Export failed — check that the case still exists and you have the ANALYST role.');
        } finally {
            setExporting(false);
        }
    };

    return (
        <Dialog fullWidth maxWidth="sm" open={open} onClose={onClose}>
            <DialogTitle>
                <Stack direction="row" spacing={1.5} alignItems="center">
                    <IosShare />
                    <Typography variant="h6">Export case as STIX 2.1</Typography>
                    <Chip size="small" variant="outlined" label={caseName || 'no case'} />
                </Stack>
            </DialogTitle>
            <DialogContent dividers>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                <Stack spacing={2}>
                    <Button variant="contained" startIcon={exporting ? <CircularProgress size={16} /> : <DownloadIcon />}
                            disabled={!caseId || exporting} onClick={handleExport}>
                        {exporting ? 'Building bundle…' : 'Download bundle'}
                    </Button>
                    <Typography variant="caption" color="text.secondary">
                        The bundle contains the case&apos;s IoCs as STIX 2.1 SCOs and indicators. Every
                        export is persisted and traced in the audit trail.
                    </Typography>
                    <Divider />
                    <Typography variant="subtitle2">Past exports of this case</Typography>
                    {isAdmin && (
                        <Alert severity="info">
                            Exports protect the case from deletion. Purging a snapshot
                            (admin) removes that protection.
                        </Alert>
                    )}
                    {loadingHistory && <CircularProgress size={20} />}
                    {history && history.length === 0 && (
                        <Typography variant="caption" color="text.secondary">No export yet.</Typography>
                    )}
                    {history && history.length > 0 && (
                        <Table size="small">
                            <TableHead>
                                <TableRow>
                                    <TableCell>Date</TableCell>
                                    <TableCell>By</TableCell>
                                    <TableCell align="right">Objects</TableCell>
                                    {isAdmin && <TableCell align="right">Actions</TableCell>}
                                </TableRow>
                            </TableHead>
                            <TableBody>
                                {history.map((e) => (
                                    <TableRow key={e.id_export}>
                                        <TableCell>{new Date(e.created_at).toLocaleString()}</TableCell>
                                        <TableCell>{e.created_by__username ?? '—'}</TableCell>
                                        <TableCell align="right">{e.object_count}</TableCell>
                                        {isAdmin && (
                                            <TableCell align="right">
                                                <Button
                                                    size="small" color="warning"
                                                    startIcon={<DeleteIcon/>}
                                                    onClick={() => handlePurge(e.id_export)}>
                                                    Purge
                                                </Button>
                                            </TableCell>
                                        )}
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    )}
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Close</Button>
            </DialogActions>
        </Dialog>
    );
}
