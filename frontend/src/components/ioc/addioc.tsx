// frontend/src/components/ioc/addioc.tsx
import React from 'react';
import { useSessionStorageState, useNotifications } from '@toolpad/core';
import {
    Button, Dialog, DialogActions, DialogContent, DialogProps, DialogTitle,
    MenuItem, Stack, TextField, FormHelperText, CircularProgress,
} from '@mui/material';
import { iocAPI } from '../api/api';
import { FaLinux, FaWindows, FaApple } from 'react-icons/fa';

/** Client-side IOC value sanity checks per type. They give instant
 *  feedback; the backend remains authoritative. */
function validateValue(type: string, value: string): string | null {
    const v = value.trim()
    if (!v) return 'Value is required.'
    switch (type) {
        case 'ip':
        case 'ipv4': {
            if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(v)) return 'Not a valid IPv4 address.'
            const parts = v.split('.').map(Number)
            if (parts.some(p => p > 255)) return 'Not a valid IPv4 address.'
            return null
        }
        case 'ipv6':
            if (!/^[0-9a-f:]{2,45}$/i.test(v) || !v.includes(':'))
                return 'Not a valid IPv6 address.'
            return null
        case 'domain':
            if (!/^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$/i.test(v))
                return 'Not a valid domain name.'
            return null
        case 'url':
            try { const u = new URL(v); if (!u.protocol) throw 0 }
            catch { return 'Not a valid URL (include the scheme).' }
            return null
        case 'md5':
            if (!/^[a-f0-9]{32}$/i.test(v)) return 'MD5 must be 32 hex characters.'
            return null
        case 'sha1':
            if (!/^[a-f0-9]{40}$/i.test(v)) return 'SHA-1 must be 40 hex characters.'
            return null
        case 'sha256':
            if (!/^[a-f0-9]{64}$/i.test(v)) return 'SHA-256 must be 64 hex characters.'
            return null
        case 'email':
            if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) return 'Not a valid email address.'
            return null
        default:
            return null   // free-form types: no client constraint
    }
}

const COMMON_TYPES = ['ip', 'domain', 'url', 'sha256'];

export function IocDialog({ open, onClose = () => {} }: DialogProps) {
    const [iocType, setIocType] = React.useState('')
    const [iocValue, setIocValue] = React.useState('')
    const [iocSrc, setIocSrc] = React.useState('')
    const [currentCas] = useSessionStorageState('cas', '')
    const [listSources] = useSessionStorageState('listsources', '[]')
    const [listIocType, setListIocType] = React.useState<any[]>([])
    const [submitting, setSubmitting] = React.useState(false)
    const [touched, setTouched] = React.useState(false)
    const notification = useNotifications()

    const caseId = React.useMemo(() => {
        try { return JSON.parse(currentCas || '{}').id_case ?? '' } catch { return '' }
    }, [currentCas])
    const sources: any[] = React.useMemo(() => {
        try { return JSON.parse(listSources || '[]') } catch { return [] }
    }, [listSources])

    // Reset the form each time the dialog opens (no stale values from the
    // previous add, especially when the case changed meanwhile).
    React.useEffect(() => {
        if (open) {
            setIocType(''); setIocValue(''); setIocSrc(''); setTouched(false)
        }
    }, [open])

    React.useEffect(() => {
        if (!open) return
        const fetchData = async () => {
            try {
                const res = await iocAPI.getIOCtypes()
                setListIocType(res.data ?? [])
            } catch (error) {
                console.error('Error when getting the list of IOC types:', error)
                notification.show('Failed to load IOC types', { autoHideDuration: 3000, severity: 'error' })
            }
        };
        fetchData();
    }, [open, notification])

    const valueError = touched ? validateValue(iocType, iocValue) : null
    const typeMissing = touched && !iocType
    const srcMissing = touched && !iocSrc
    const canSubmit = Boolean(iocType && iocValue && iocSrc && caseId)
        && !submitting
        && !validateValue(iocType, iocValue)

    const AddIOC = async () => {
        setTouched(true)
        if (!canSubmit) return
        setSubmitting(true)
        try {
            const body = new FormData()
            body.append('ioc_case', caseId)
            body.append('ioc_type', iocType)
            body.append('ioc_value', iocValue.trim())
            body.append('ioc_src', iocSrc)
            await iocAPI.addIOC(body)
            notification.show(`IOC added — ${iocValue.trim()}`, { autoHideDuration: 3000, severity: 'success' })
            onClose({}, 'backdropClick')
        } catch (error: any) {
            const detail = error?.response?.data?.detail
            notification.show(detail ?? `Error when adding ${iocValue}`, { autoHideDuration: 4000, severity: 'error' })
        } finally {
            setSubmitting(false)
        }
    }

    return (
        <Dialog fullWidth open={open} onClose={() => onClose({}, 'backdropClick')} maxWidth="sm">
            <DialogTitle>Add an IOC</DialogTitle>
            <DialogContent>
                <Stack spacing={2} sx={{ mt: 1 }}>
                    {/* Case (read-only context) */}
                    <TextField
                        fullWidth label="Case" variant="standard"
                        value={(() => { try { return JSON.parse(currentCas || '{}').case_name ?? '—' } catch { return '—' } })()}
                        helperText="The IOC is attached to the currently selected case."
                        InputProps={{ readOnly: true }}
                    />
                    {/* Source (evidence the indicator was extracted from) */}
                    <TextField
                        fullWidth label="Source" select required
                        error={srcMissing}
                        helperText={srcMissing ? 'Pick the evidence this IOC came from.' : 'Which evidence was this indicator extracted from?'}
                        value={iocSrc}
                        onChange={(e) => setIocSrc(e.target.value)}
                    >
                        {sources.length === 0 && (
                            <MenuItem disabled value="">No source on this case</MenuItem>
                        )}
                        {sources.map((value: any) => (
                            <MenuItem key={value.id_source} value={value.id_source}>
                                <Stack direction="row" spacing={1} alignItems="center">
                                    {value.source_os === 'linux' && <FaLinux size={14}/>}
                                    {value.source_os === 'macos' && <FaApple size={14}/>}
                                    {value.source_os !== 'linux' && value.source_os !== 'macos' && <FaWindows size={14}/>}
                                    <span>{value.source_name ?? value.id_source}</span>
                                </Stack>
                            </MenuItem>
                        ))}
                    </TextField>
                    {/* Type — common types pinned at the top of the list */}
                    <TextField
                        fullWidth label="Type" select required
                        error={typeMissing}
                        helperText={typeMissing ? 'Type is required.' : 'Indicator type — used for pivoting and STIX export.'}
                        value={iocType}
                        onChange={(e) => setIocType(e.target.value)}
                    >
                        {(listIocType ?? []).map((value: any) => (
                            <MenuItem key={value.ioctype_value} value={value.ioctype_value}>
                                <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between" sx={{width: '100%'}}>
                                    <span>{value.ioctype_value}</span>
                                    {COMMON_TYPES.includes(value.ioctype_value) && (
                                        <FormHelperText sx={{ m: 0 }}>common</FormHelperText>
                                    )}
                                </Stack>
                            </MenuItem>
                        ))}
                    </TextField>
                    {/* Value — instant per-type validation */}
                    <TextField
                        fullWidth label="Value" required
                        multiline={iocType === 'url'}
                        error={Boolean(valueError)}
                        helperText={valueError ?? 'The indicator itself — IP, domain, hash, URL…'}
                        value={iocValue}
                        onChange={(e) => setIocValue(e.target.value)}
                        onBlur={() => setTouched(true)}
                        onKeyDown={(e) => { if (e.key === 'Enter' && canSubmit) AddIOC() }}
                        autoFocus
                    />
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={() => onClose({}, 'backdropClick')}>Cancel</Button>
                <Button
                    onClick={AddIOC} variant="contained"
                    disabled={!canSubmit}
                    startIcon={submitting ? <CircularProgress size={16}/> : undefined}
                >
                    Add IOC
                </Button>
            </DialogActions>
        </Dialog>
    )
}
