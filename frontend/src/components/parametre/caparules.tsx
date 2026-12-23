// frontend/src/components/parametre/caparules.tsx
'use client'
import * as React from 'react';
import { settingsAPI, type CapaStatus } from '../api/api';
import { useNotifications } from '@toolpad/core';
import {
    Accordion, AccordionDetails, AccordionSummary,
    Alert, Box, Button, Chip, Stack, Typography,
} from '@mui/material';
import { ExpandMore, Memory, UploadFile } from '@mui/icons-material';
import useIsAdmin from '../api/useIsAdmin';

/**
 * CAPA (Mandiant) panel (ADMIN only).
 *
 * - Check: GET  /settings/capa/rules/  -> binary presence, rule count, versions
 * - Update: POST /settings/capa/rules/ with `capa_zip` -> installs a capa
 *   release zip (standalone binary + capa-rules), replacing external/capa.
 */
export default function CapaRules() {
    const notification = useNotifications();
    const [isAdmin, isAdminLoading] = useIsAdmin();

    const [status, setStatus] = React.useState<CapaStatus | null>(null);
    const [checking, setChecking] = React.useState(false);
    const [uploading, setUploading] = React.useState(false);
    const [error, setError] = React.useState('');
    const [lastResult, setLastResult] = React.useState('');
    const fileInputRef = React.useRef<HTMLInputElement | null>(null);

    const checkStatus = React.useCallback(async () => {
        setChecking(true);
        setError('');
        try {
            const res = await settingsAPI.getCapaStatus();
            setStatus(res.data);
        } catch (e: any) {
            setError(e?.response?.status === 403
                ? 'Administrator role required to check the CAPA installation.'
                : 'Failed to check the CAPA installation.');
        } finally {
            setChecking(false);
        }
    }, []);

    React.useEffect(() => { if (isAdmin) checkStatus(); }, [isAdmin, checkStatus]);

    const installZip = async (file: File) => {
        setUploading(true);
        setError('');
        setLastResult('');
        try {
            const res = await settingsAPI.installCapaZip(file);
            const data = res.data;
            setLastResult(
                `CAPA installed: binary ${data.version ?? '?'}, ` +
                `rules ${data.rule_count_before} -> ${data.rule_count_after}.`
            );
            notification.show('CAPA updated from zip.', {
                autoHideDuration: 3000, severity: 'success',
            });
            await checkStatus();
        } catch (e: any) {
            const data = e?.response?.data;
            const detail = data?.error || data?.detail || '';
            setError(detail
                ? `Upload failed: ${detail}`
                : (e?.response?.status === 403
                    ? 'Administrator role required to upload CAPA.'
                    : 'Failed to upload the CAPA zip.'));
            notification.show('CAPA upload failed.', {
                autoHideDuration: 4000, severity: 'error',
            });
        } finally {
            setUploading(false);
            if (fileInputRef.current) fileInputRef.current.value = '';
        }
    };

    return (
        <Accordion>
            <AccordionSummary expandIcon={<ExpandMore />}>
                <Stack direction="row" spacing={1} alignItems="center">
                    <Memory fontSize="small" />
                    <Typography>CAPA — Static Analysis</Typography>
                </Stack>
            </AccordionSummary>

            <AccordionDetails>
                {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}
                {lastResult && <Alert severity="success" sx={{ mb: 2 }}>{lastResult}</Alert>}

                {!isAdminLoading && !isAdmin && (
                    <Alert severity="info">
                        CAPA management requires the Administrator role.
                    </Alert>
                )}

                {isAdmin && status && (
                    <Stack spacing={2}>
                        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                            <Chip size="small"
                                  color={status.binary_exists ? 'success' : 'error'}
                                  label={status.binary_exists
                                      ? `Binary v${status.version ?? '?'}`
                                      : 'Binary missing'} />
                            <Chip size="small"
                                  color={status.rules_exists ? 'success' : 'error'}
                                  label={`${status.rule_count} rule(s)`} />
                            {status.rules_version &&
                                <Chip size="small" variant="outlined"
                                      label={`Rules v${status.rules_version}`} />}
                            <Box sx={{ flexGrow: 1 }} />
                            <Button size="small" startIcon={<UploadFile />}
                                    variant="outlined" component="label"
                                    disabled={uploading}>
                                {uploading ? 'Installing…' : 'Install release zip'}
                                <input ref={fileInputRef} type="file" accept=".zip"
                                       hidden
                                       onChange={(e) => {
                                           const f = e.target.files?.[0];
                                           if (f) installZip(f);
                                       }} />
                            </Button>
                        </Stack>
                        <Typography variant="caption" color="text.secondary">
                            Install a capa release zip (standalone binary + capa-rules, e.g.
                            capa-v10.0.0-linux). Binary: /backend/external/capa/capa —
                            Rules: /backend/external/capa/rules.
                        </Typography>
                    </Stack>
                )}
            </AccordionDetails>
        </Accordion>
    );
}
