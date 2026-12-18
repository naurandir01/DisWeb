// frontend/src/components/ioc/stiximport.tsx
'use client'
import * as React from 'react';
import {
    Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent,
    DialogTitle, Divider, List, ListItem, ListItemText, MenuItem, Stack, TextField, Typography,
} from '@mui/material';
import { FileUpload, Send } from '@mui/icons-material';
import { stixAPI } from '../api/api';
import type { CaseEntry, ReportEntry, SourceEntry } from '../api/stixtypes';

// ---- STIX 2.1 import dialog --------------------------------------------------
// Forensic posture mirrors the backend: preview before write (validate dry-run),
// explicit source attachment (chain of custody), and a full report after import.
// All error paths surface notifications; nothing is written silently.

export interface StixImportDialogProps {
    /** Selected case (must have at least one source to attach imported IoCs to) */
    caseId: string;
    caseName: string;
    sources: SourceEntry[];
    open: boolean;
    onClose: () => void;
    /** Called after a successful import so the parent can reload the IoC grid */
    onImported: (report: ReportEntry) => void;
}

export default function StixImportDialog({
    caseId, caseName, sources, open, onClose, onImported,
}: StixImportDialogProps) {
    const [file, setFile] = React.useState<File | null>(null);
    const [bundle, setBundle] = React.useState<any | null>(null);
    const [sourceId, setSourceId] = React.useState<string>('');
    const [validating, setValidating] = React.useState(false);
    const [importing, setImporting] = React.useState(false);
    const [validateReport, setValidateReport] = React.useState<{ objects: number, importable: number, other: number } | null>(null);
    const [error, setError] = React.useState<string | null>(null);

    // Reset everything when the dialog closes so a stale bundle/report
    // from a previous session cannot be accidentally re-imported.
    React.useEffect(() => {
        if (!open) {
            setFile(null); setBundle(null); setSourceId('');
            setValidateReport(null); setError(null);
        }
    }, [open]);

    const onPickFile = async (f: File | null) => {
        setFile(f); setBundle(null); setValidateReport(null); setError(null);
        if (!f) return;
        try {
            const text = await f.text();
            const parsed = JSON.parse(text);
            if (parsed?.type !== 'bundle' || !Array.isArray(parsed.objects)) {
                throw new Error('not a STIX bundle');
            }
            setBundle(parsed);
        } catch {
            setError(`"${f.name}" is not a valid STIX 2.1 bundle (expected {"type":"bundle","objects":[...]})`);
        }
    };

    // Dry-run: server counts importable / skipped objects without writing.
    const handleValidate = async () => {
        if (!bundle || !caseId || !sourceId) return;
        setValidating(true); setError(null);
        try {
            const res = await stixAPI.validateBundle(caseId, sourceId, bundle);
            setValidateReport(res.data);
        } catch (e: any) {
            const msg = e?.response?.data
                ? Object.values(e.response.data).flat().join(' ')
                : 'Validation request failed';
            setError(String(msg));
        } finally {
            setValidating(false);
        }
    };

    // Real import: strict all-or-nothing server-side, audited STIX_IMPORT.
    const handleImport = async () => {
        if (!bundle || !caseId || !sourceId) return;
        setImporting(true); setError(null);
        try {
            const res = await stixAPI.importBundle(caseId, sourceId, bundle);
            onImported(res.data.report);
            onClose();
        } catch (e: any) {
            const msg = e?.response?.data
                ? Object.values(e.response.data).flat().join(' ')
                : 'Import request failed';
            setError(String(msg));
        } finally {
            setImporting(false);
        }
    };

    const canValidate = Boolean(bundle && caseId && sourceId && !validating && !importing);
    const canImport  = Boolean(validateReport && bundle && caseId && sourceId && !importing);

    return (
        <Dialog fullWidth maxWidth="sm" open={open} onClose={onClose}>
            <DialogTitle>
                <Stack direction="row" spacing={1.5} alignItems="center">
                    <FileUpload />
                    <Typography variant="h6">Import STIX 2.1 bundle</Typography>
                    <Chip size="small" variant="outlined" label={caseName || 'no case'} />
                </Stack>
            </DialogTitle>
            <DialogContent dividers>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

                <Stack spacing={2}>
                    {/* --- Step 1: pick the bundle file --- */}
                    <Stack direction="row" spacing={1} alignItems="center">
                        <Button variant="outlined" component="label" startIcon={<FileUpload />}>
                            {file ? file.name : 'Choose STIX bundle (.json)'}
                            <input hidden type="file" accept="application/json,.json"
                                   onChange={(e) => onPickFile(e.target.files?.[0] ?? null)} />
                        </Button>
                        {bundle && (
                            <Chip size="small" color="success" variant="outlined"
                                  label={`${bundle.objects.length} objects`} />
                        )}
                    </Stack>

                    {/* --- Step 2: choose the evidence source to attach to --- */}
                    <TextField select required size="small" label="Attach imported IoCs to source"
                               value={sourceId} onChange={(e) => { setSourceId(e.target.value); setValidateReport(null); }}>
                        {sources.map((s) => (
                            <MenuItem key={s.id_source} value={s.id_source}>
                                {s.source_name} {s.source_type ? `(${s.source_type})` : ''}
                            </MenuItem>
                        ))}
                    </TextField>
                    {sources.length === 0 && (
                        <Alert severity="warning">
                            This case has no evidence source yet — imported IoCs must be attached to one.
                        </Alert>
                    )}

                    {/* --- Step 3: dry-run preview --- */}
                    <Stack direction="row" spacing={1} alignItems="center">
                        <Button variant="outlined" startIcon={validating ? <CircularProgress size={16} /> : null}
                                disabled={!canValidate} onClick={handleValidate}>
                            Preview import
                        </Button>
                        <Typography variant="caption" color="text.secondary">
                            Dry-run on the server — nothing is written.
                        </Typography>
                    </Stack>

                    {validateReport && (
                        <Box sx={{ border: '1px solid rgba(0,0,0,0.12)', borderRadius: 1, p: 1.5 }}>
                            <Stack direction="row" spacing={1} sx={{ mb: 1 }}>
                                <Chip size="small" color="primary" label={`${validateReport.objects} objects`} />
                                <Chip size="small" color="success" label={`${validateReport.importable} importable`} />
                                <Chip size="small" color="warning" label={`${validateReport.other} skipped`} />
                            </Stack>
                            {validateReport.other > 0 && (
                                <Typography variant="caption" color="text.secondary">
                                    Skipped objects are listed in the import report — patterns the server cannot
                                    parse canonically are never guessed.
                                </Typography>
                            )}
                        </Box>
                    )}
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose}>Cancel</Button>
                <Button variant="contained" startIcon={importing ? <CircularProgress size={16} /> : <Send />}
                        disabled={!canImport} onClick={handleImport}>
                    {importing ? 'Importing…' : 'Import'}
                </Button>
            </DialogActions>
        </Dialog>
    );
}
