// frontend/src/components/parametre/hayabusarules.tsx
'use client'
import * as React from 'react';
import { settingsAPI, HayabusaRulesStatus } from '../api/api';
import { useNotifications } from '@toolpad/core';
import {
    Accordion, AccordionSummary, AccordionDetails, AccordionActions,
    Alert, Box, Button, Chip, Stack, Typography,
} from '@mui/material';
import { ExpandMore, Refresh, Rule, UploadFile } from '@mui/icons-material';
import useIsAdmin from '../api/useIsAdmin';

/**
 * Hayabusa rules panel (ADMIN only).
 *
 * - Check: GET  /settings/hayabusa/rules/  -> dir status, rule count, git HEAD
 * - Update: POST /settings/hayabusa/rules/ -> `hayabusa update-rules` (git pull
 *   of the official hayabusa-rules repo), then refreshes the status.
 * - Upload: POST /settings/hayabusa/rules/ with a `hayabusa_zip` file part ->
 *   installs a manual Hayabusa release zip (replaces external/hayabusa).
 */
export default function HayabusaRules() {
    const notification = useNotifications();
    const [isAdmin, isAdminLoading] = useIsAdmin();

    const [status, setStatus] = React.useState<HayabusaRulesStatus | null>(null);
    const [loading, setLoading] = React.useState<boolean>(false);
    const [checking, setChecking] = React.useState<boolean>(false);
    const [updating, setUpdating] = React.useState<boolean>(false);
    const [uploading, setUploading] = React.useState<boolean>(false);
    const [error, setError] = React.useState<string>('');
    const [lastResult, setLastResult] = React.useState<string>('');
    const fileInputRef = React.useRef<HTMLInputElement | null>(null);

    const checkRules = React.useCallback(async () => {
        setChecking(true);
        setError('');
        try {
            const res = await settingsAPI.getHayabusaRules();
            setStatus(res.data);
        } catch (e: any) {
            setError(e?.response?.status === 403
                ? 'Administrator role required to check Hayabusa rules.'
                : 'Failed to check Hayabusa rules.');
        } finally {
            setChecking(false);
        }
    }, []);

    const updateRules = async () => {
        setUpdating(true);
        setError('');
        setLastResult('');
        try {
            const res = await settingsAPI.updateHayabusaRules();
            const data = res.data;
            setLastResult(
                `Rules updated: ${data.rule_count_before} -> ${data.rule_count_after} rule(s).`
            );
            notification.show('Hayabusa rules updated.', {
                autoHideDuration: 3000, severity: 'success',
            });
            await checkRules();
        } catch (e: any) {
            // 502: update-rules failed. Surface git's output so the admin
            // understands why (no network, repo not a checkout, ...).
            const data = e?.response?.data;
            const detail = data?.stderr || data?.stdout || '';
            setError(detail
                ? `Update failed: ${detail}`
                : (e?.response?.status === 403
                    ? 'Administrator role required to update Hayabusa rules.'
                    : 'Failed to update Hayabusa rules.'));
            notification.show('Hayabusa rules update failed.', {
                autoHideDuration: 4000, severity: 'error',
            });
        } finally {
            setUpdating(false);
        }
    };

    const uploadZip = async (file: File) => {
        if (!file.name.toLowerCase().endsWith('.zip')) {
            setError('Please choose a .zip archive (hayabusa.zip).');
            return;
        }
        setUploading(true);
        setError('');
        setLastResult('');
        try {
            const res = await settingsAPI.uploadHayabusaZip(file);
            const data = res.data;
            setLastResult(
                `Hayabusa installed from ${file.name}: ${data.files} file(s), ` +
                `rules ${data.rule_count_before} -> ${data.rule_count_after}.`
            );
            notification.show('Hayabusa updated from zip.', {
                autoHideDuration: 3000, severity: 'success',
            });
            await checkRules();
        } catch (e: any) {
            const data = e?.response?.data;
            // Backend error contract: structured payloads carry `error`
            // (hayabusa operations) or `detail` (unified DRF handler).
            const detail = data?.error || data?.detail || '';
            setError(detail
                ? `Upload failed: ${detail}`
                : (e?.response?.status === 403
                    ? 'Administrator role required to upload Hayabusa.'
                    : 'Failed to upload Hayabusa zip.'));
            notification.show('Hayabusa upload failed.', {
                autoHideDuration: 4000, severity: 'error',
            });
        } finally {
            setUploading(false);
            if (fileInputRef.current) fileInputRef.current.value = '';
        }
    };

    return (
        <Accordion defaultExpanded>
            <AccordionSummary expandIcon={<ExpandMore />}>
                <Stack direction="row" spacing={1} alignItems="center">
                    <Rule fontSize="small" />
                    <Typography>Hayabusa Rules</Typography>
                </Stack>
            </AccordionSummary>

            <AccordionDetails>
                {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

                {!isAdminLoading && !isAdmin && (
                    <Alert severity="info">
                        Hayabusa rules management requires the Administrator role.
                    </Alert>
                )}

                {isAdmin && (
                    <Stack spacing={2}>
                        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                            <Chip
                                icon={<Rule />}
                                label={status
                                    ? `${status.rule_count} rule(s)`
                                    : 'Not checked'}
                                color={status
                                    ? (status.rule_count > 0 ? 'success' : 'warning')
                                    : 'default'}
                                variant="outlined"
                            />
                            {status?.git_head && (
                                <Chip label={`rules @ ${status.git_head}`} variant="outlined" size="small" />
                            )}
                            {status?.version && (
                                <Chip label={status.version} variant="outlined" size="small" />
                            )}
                        </Stack>

                        {status && !status.exists && (
                            <Alert severity="warning">
                                Rules directory not found: {status.rules_dir}
                            </Alert>
                        )}
                        {status && status.exists && status.rule_count === 0 && (
                            <Alert severity="warning">
                                No Hayabusa rules installed yet. Click “Update rules”.
                            </Alert>
                        )}

                        {lastResult && <Alert severity="success">{lastResult}</Alert>}

                        {status && (
                            <Typography variant="caption" color="text.secondary">
                                Directory: {status.rules_dir} — {status.file_count} file(s),{' '}
                                {status.rule_count} rule(s)
                            </Typography>
                        )}
                    </Stack>
                )}
            </AccordionDetails>

            <AccordionActions>
                <Button
                    onClick={checkRules}
                    disabled={!isAdmin || checking || updating || uploading}
                    variant="outlined"
                    startIcon={<Refresh />}
                >
                    {checking ? 'Checking…' : 'Check rules'}
                </Button>
                <Button
                    onClick={updateRules}
                    disabled={!isAdmin || updating || checking || uploading}
                    variant="contained"
                >
                    {updating ? 'Updating…' : 'Update rules'}
                </Button>
                <Button
                    component="label"
                    disabled={!isAdmin || updating || checking || uploading}
                    variant="outlined"
                    startIcon={<UploadFile />}
                >
                    {uploading ? 'Uploading…' : 'Upload hayabusa.zip'}
                    <input
                        ref={fileInputRef}
                        type="file"
                        accept=".zip,application/zip"
                        hidden
                        onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) uploadZip(f);
                        }}
                    />
                </Button>
            </AccordionActions>
        </Accordion>
    );
}
