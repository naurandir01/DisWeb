// frontend/src/components/source/customtoolbarsource.tsx
'use client'
import * as React from 'react';
import {
    Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogContentText,
    DialogProps, DialogTitle, FormControlLabel, MenuItem, Switch, TextField,
    Typography,
} from '@mui/material';
import { useDialogs, useSessionStorageState, useNotifications, PageHeaderToolbar } from '@toolpad/core';
import { sourceAPI, caseAPI } from '../api/api';

function CasDialog({open, onClose = () => {}}: DialogProps){
    const [listSourceNotLink, setListSourceNotLink] = React.useState<any[]>([])
    const [currentCas] = useSessionStorageState('cas', '')
    const [sourceToLink, setSourceToLink] = React.useState('')
    const [isencrypted, setIsEncrypted] = React.useState(false)
    const [key_type, setKeyType] = React.useState('PASSPHRASE')
    const [key_value, setKeyValue] = React.useState('')
    const [listSources, setListSources] = useSessionStorageState('listsources', '')
    const [isSubmitting, setIsSubmitting] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)
    const notification = useNotifications()

    const caseId = React.useMemo(() => {
        try { return JSON.parse(currentCas || '{}').id_case ?? '' } catch { return '' }
    }, [currentCas])

    React.useEffect(() => {
        if (!caseId) return
        const fechData = async () => {
            try {
                const res = await caseAPI.getCaseSourceNotLink(caseId)
                setListSourceNotLink(res.data)
            } catch (error){
                console.error('Error when getting unlinked sources:', error)
            }
        };
        fechData();
    }, [caseId, open])

    // Validation before submission: encrypted sources need a non-empty key
    const canSubmit = sourceToLink !== ''
        && (!isencrypted || key_value.trim() !== '')
        && !isSubmitting

    const Creation = async () => {
        if (!canSubmit) return
        setIsSubmitting(true)
        setError(null)
        try {
            const bodyformData = new FormData()
            bodyformData.append('src_case', currentCas || '')
            bodyformData.append('src_path', sourceToLink)
            bodyformData.append('crypt_key_type', isencrypted ? key_type : '')
            bodyformData.append('crypt_key_value', isencrypted ? key_value : '')
            await sourceAPI.addSource(bodyformData)
            const res = await caseAPI.getCaseSources(caseId)
            setListSources(JSON.stringify(res.data))
            notification.show('Source added. Ingestion runs in the background — this may take a while for large images.',
                {autoHideDuration: 5000, severity: 'success'})
            onClose({}, 'backdropClick')
        } catch (e: any) {
            // Ingestion can legitimately fail (wrong decrypt key, unreadable
            // image…) — surfaced in the dialog instead of a generic toast
            setError(e?.response?.data?.detail
                ?? 'Failed to add the source. Check the path and the decryption key.')
        } finally {
            setIsSubmitting(false)
        }
    }

    return (
        <Dialog fullWidth open={open} onClose={() => onClose({}, 'backdropClick')}>
        <DialogTitle>New source</DialogTitle>
            <DialogContent>
        <DialogContentText sx={{ mb: 2 }}>
            Link an evidence image already uploaded on the server to this case.
            Ingestion (SHA-256 baseline, plugin enumeration, user extraction)
            runs asynchronously once the source is added.
        </DialogContentText>
        {/* FIX: select had no `value` — the UI state desynced from
            what was actually selected (submitting an empty path) */}
        <TextField id="listSourceNonLier" select fullWidth required
            label="Evidence image"
            helperText={sourceToLink
                ? undefined
                : 'Only images inside this case folder that are not linked yet are listed.'}
            value={sourceToLink}
            onChange={(event: any) => setSourceToLink(event.target.value)}
        >
            {listSourceNotLink.length === 0 && (
                <MenuItem disabled value="">No unlinked image found on the server</MenuItem>
            )}
            {listSourceNotLink.map((src: any) => (
                // Show the FILE NAME prominently, full path as secondary text —
                // case folders nest one dir per upload, the raw path buries it.
                <MenuItem key={src} value={src}>
                    <Box>
                        <Typography variant="body2">{String(src).split('/').pop()}</Typography>
                        <Typography variant="caption" color="text.secondary"
                                    sx={{ display: 'block', maxWidth: 420, overflow: 'hidden',
                                          textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {src}
                        </Typography>
                    </Box>
                </MenuItem>
            ))}
        </TextField>
        <FormControlLabel
            control={<Switch checked={isencrypted} onChange={(e) => setIsEncrypted(e.target.checked)} />}
            label="Encrypted image (LUKS / BitLocker)"
            sx={{ mt: 1.5 }}
        />
        {isencrypted &&
            <Box sx={{display: 'grid', gap: 1.5, mt: 1}}>
                <TextField id="key_type" select fullWidth
                    label="Key type"
                    value={key_type}
                    onChange={(event: any) => setKeyType(event.target.value)}
                >
                    <MenuItem value='PASSPHRASE'>Passphrase</MenuItem>
                    <MenuItem value='RECOVERY_KEY'>Recovery key</MenuItem>
                </TextField>
                <TextField id="crypt_key" fullWidth required={isencrypted}
                    type="password"
                    label="Decryption key"
                    helperText="Stored encrypted and traced in the audit trail — a wrong key fails ingestion, not analysis."
                    value={key_value}
                    onChange={(event: any) => setKeyValue(event.target.value)}
                />
            </Box>
        }
        {error && <Alert severity="error" sx={{mt: 2}}>{error}</Alert>}
            </DialogContent>
            <DialogActions>
                <Button onClick={Creation} disabled={!canSubmit}>
                    {isSubmitting ? 'Adding…' : 'Add source'}
                </Button>
                <Button onClick={() => onClose({}, 'backdropClick')} disabled={isSubmitting}>Cancel</Button>
            </DialogActions>
        </Dialog>
    )
}

export default function CustomToolBarSource(){
    const dialogs = useDialogs()
    return (
        <PageHeaderToolbar>
            <Button variant='outlined' onClick={async () => {
                await dialogs.open(CasDialog)
            }}>
                ADD NEW SOURCE
            </Button>
        </PageHeaderToolbar>
    )
}
