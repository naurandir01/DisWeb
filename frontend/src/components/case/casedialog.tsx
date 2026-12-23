// frontend/src/components/case/casedialog.tsx
'use client'
import * as React from 'react';
import {
    Alert, Button, Dialog, DialogActions, DialogContent, DialogContentText,
    DialogProps, DialogTitle, TextField,
} from '@mui/material';
import { caseAPI } from '../api/api';
import { useSessionStorageState, useNotifications } from '@toolpad/core';

/** Mirror of the backend validation (case/views.py): the name becomes a
 *  filesystem path (CASE_DIRECTORY/<name>) and a Meili index prefix, so
 *  separators, traversal and control characters are rejected — feedback
 *  before the round-trip instead of a bare 400. */
function validateName(name: string): string | null {
    const n = name.trim()
    if (!n) return 'Case name is required.'
    if (n.length > 250) return 'Too long (max 250 characters).'
    if (n.includes('/') || n.includes('\\')) return 'Slashes are not allowed.'
    if (n.includes('..')) return '".." is not allowed.'
    if (/[\x00\r\n\t]/.test(n)) return 'Control characters are not allowed.'
    return null
}

export function CaseDialog({ open, onClose = () => {}, onSuccess }: DialogProps & {
    /** Called after a successful creation so the parent can refresh its list. */
    onSuccess?: () => void
}) {
    const [caseName, setCaseName] = React.useState('')
    const [caseDescription, setCaseDescription] = React.useState('')
    const [isSubmitting, setIsSubmitting] = React.useState(false)
    const [touched, setTouched] = React.useState(false)
    const [error, setError] = React.useState<string | null>(null)
    const notification = useNotifications()
    const [, setListCas] = useSessionStorageState('listeCas', '[]')

    // Fresh form on every open
    React.useEffect(() => {
        if (open) {
            setCaseName(''); setCaseDescription(''); setTouched(false); setError(null)
        }
    }, [open])

    const nameError = touched ? validateName(caseName) : null
    const canSubmit = Boolean(caseName.trim()) && !validateName(caseName) && !isSubmitting

    const onCreate = async () => {
        setTouched(true)
        if (!canSubmit) return
        setIsSubmitting(true)
        setError(null)
        try {
            const body = new FormData()
            body.append('case_name', caseName.trim())
            body.append('case_description', caseDescription.trim())
            await caseAPI.addCase(body, { headers: {'Content-Type': 'multipart/form-data'} })
            const res = await caseAPI.getCases()
            setListCas(JSON.stringify(res.data))
            notification.show(`New case "${caseName.trim()}" created`,
                { autoHideDuration: 3000, severity: 'success' })
            onSuccess?.()
            onClose({}, 'backdropClick')
        } catch (e: any) {
            if (e?.response?.status === 403) {
                setError('Only administrators can create cases.')
            } else {
                setError(e?.response?.data?.detail
                    ?? `Failed to create the case "${caseName.trim()}".`)
            }
        } finally {
            setIsSubmitting(false)
        }
    }

    return (
        <Dialog fullWidth maxWidth="sm" open={open} onClose={() => onClose({}, 'backdropClick')}>
            <DialogTitle>New case</DialogTitle>
            <DialogContent>
                <DialogContentText sx={{ mb: 2 }}>
                    A case groups evidence sources, artefacts and indicators of compromise
                    for one investigation.
                </DialogContentText>
                <TextField
                    autoFocus fullWidth required
                    label="Case name"
                    placeholder="e.g. Ransomware-2026-12"
                    error={Boolean(nameError)}
                    helperText={nameError ?? 'Used as folder and index name — no slashes or "..".'}
                    value={caseName}
                    onChange={(e) => setCaseName(e.target.value)}
                    onBlur={() => setTouched(true)}
                    onKeyDown={(e) => { if (e.key === 'Enter' && canSubmit) onCreate() }}
                    inputProps={{ maxLength: 250 }}
                />
                <TextField
                    fullWidth multiline rows={3}
                    label="Description (optional)"
                    placeholder="Context, reference number, client…"
                    helperText="Free text — helps colleagues understand the investigation."
                    value={caseDescription}
                    onChange={(e) => setCaseDescription(e.target.value)}
                    sx={{ mt: 2 }}
                />
                {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose({}, 'backdropClick')} disabled={isSubmitting}>Cancel</Button>
                <Button onClick={onCreate} variant="contained" disabled={!canSubmit}>
                    {isSubmitting ? 'Creating…' : 'Create case'}
                </Button>
            </DialogActions>
        </Dialog>
    )
}
