'use client'
import * as React from 'react';
import { useDialogs, useNotifications } from '@toolpad/core';
import { DataGrid, GridActionsCellItem, GridRowId } from '@mui/x-data-grid';
import {
    Accordion, AccordionActions, AccordionDetails, AccordionSummary,
    Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
    Stack, TextField, Typography, Box, Stepper, Step, StepLabel,
} from '@mui/material';
import { Delete, Edit, ExpandMore, Refresh, Rule } from '@mui/icons-material';
import { DialogProps } from '@toolpad/core/useDialogs';
import { yaraAPI, YaraRule } from '../api/api';
import { useUserRole } from '../api/useIsAdmin';

const YARA_TEMPLATE = `rule MySampleRule
{
    meta:
        author = "Cyber Incident Responder"
        description = "Suspicious strings"
        date = "2024-01-01"

    strings:
        $s1 = "powershell.exe -enc" ascii wide nocase
        $s2 = { 4D 5A 90 00 } // MZ header

    condition:
        any of them
}`

const YARA_STEPS = [
    'Name the rule — a short identifier, e.g. `SuspiciousPowerShell`.',
    'Describe it — who/what it detects, so analysts know the intent.',
    'Paste the YARA content. A rule needs `rule <name> { ... }`, a `strings:` section (optional) and a `condition:`. Start from the template on the right, then adjust the strings and condition.',
    'Click Add. The rule is saved and can be run on any source from its YARA panel.',
]

function YaraGuide() {
    return (
        <Box>
            <Typography variant="subtitle2" gutterBottom>How to write a Yara rule</Typography>
            <Stepper orientation="vertical" activeStep={-1}>
                {YARA_STEPS.map((step) => (
                    <Step key={step}>
                        <StepLabel>{step}</StepLabel>
                    </Step>
                ))}
            </Stepper>
            <Typography variant="subtitle2" sx={{ mt: 2 }} gutterBottom>Starter template</Typography>
            <Box
                component="pre"
                sx={{
                    m: 0, p: 1.5, borderRadius: 1, bgcolor: 'action.hover',
                    fontSize: 12, overflow: 'auto',
                }}
            >
                {YARA_TEMPLATE}
            </Box>
        </Box>
    )
}

function AddYaraRules({open, onClose}: DialogProps) {
    const [newYaraRuleName, setNewYaraRuleName] = React.useState('')
    const [newYaraRuleDescription, setNewYaraRuleDescription] = React.useState('')
    const [newYaraRuleContent, setNewYaraRuleContent] = React.useState('')
    const [error, setError] = React.useState('')
    const notification = useNotifications()

    const sendNewYaraRule = async () => {
        if (!newYaraRuleName.trim()) {
            setError('Rule name is required.')
            return
        }
        if (!/\brule\s+\S+\s*\{/.test(newYaraRuleContent)) {
            setError('Rule content must contain a `rule <name> { ... }` block.')
            return
        }
        try {
            const bodyformData = new FormData()
            bodyformData.append('yararule_name', newYaraRuleName)
            bodyformData.append('yararule_description', newYaraRuleDescription)
            bodyformData.append('yararule_content', newYaraRuleContent)
            await yaraAPI.addYaraRule(bodyformData)
            notification.show("Yara Rule Add " + newYaraRuleName, {autoHideDuration: 3000, severity: 'success'})
            onClose()
        } catch (error) {
            notification.show("Error in adding the new Yara Rule " + newYaraRuleName, {autoHideDuration: 3000, severity: 'error'})
        }
    }

    const useTemplate = () => {
        setNewYaraRuleContent(YARA_TEMPLATE)
        setError('')
    }

    return (
        <Dialog fullWidth open={open} onClose={() => onClose()} maxWidth={'lg'}>
            <DialogTitle>Adding a new yara rule</DialogTitle>
            <DialogContent>
                <Stack direction={{ xs: 'column', md: 'row' }} spacing={3}>
                    <Stack spacing={2} sx={{ flex: 2 }}>
                        {error && <Alert severity="warning">{error}</Alert>}
                        <TextField
                            label="Rule name" fullWidth variant='standard'
                            required helperText="Short unique identifier"
                            value={newYaraRuleName}
                            onChange={(event: any) => setNewYaraRuleName(event.currentTarget.value)}
                        />
                        <TextField
                            label="Rule description" fullWidth variant='standard'
                            helperText="What this rule detects"
                            value={newYaraRuleDescription}
                            onChange={(event: any) => setNewYaraRuleDescription(event.currentTarget.value)}
                        />
                        <TextField
                            label="Rule content" fullWidth variant='outlined'
                            multiline minRows={'10'}
                            value={newYaraRuleContent}
                            onChange={(event: any) => setNewYaraRuleContent(event.currentTarget.value)}
                            slotProps={{ input: { sx: { fontFamily: 'monospace', fontSize: 13 } } }}
                        />
                        <Box>
                            <Button size="small" onClick={useTemplate} variant="text">
                                Insert template
                            </Button>
                        </Box>
                    </Stack>
                    <Box sx={{ flex: 1, minWidth: 260, p: 2, borderRadius: 1, bgcolor: 'action.hover' }}>
                        <YaraGuide />
                    </Box>
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={sendNewYaraRule} variant="contained"> Add </Button>
                <Button onClick={() => onClose()}> Stop </Button>
            </DialogActions>
        </Dialog>
    )
}

function YaraRuleDetails({payload, open, onClose}: DialogProps<any>) {
    const notification = useNotifications()
    const [yaraRuleName, setYaraRuleName] = React.useState('')
    const [yaraRuleDescription, setYaraRuleDescription] = React.useState('')
    const [yaraRuleContent, setYaraRuleContent] = React.useState('')
    const [originalContent, setOriginalContent] = React.useState('')
    const [loading, setLoading] = React.useState(true)
    const [saving, setSaving] = React.useState(false)
    const [error, setError] = React.useState('')

    React.useEffect(() => {
        const fetchData = async () => {
            setLoading(true)
            setError('')
            try {
                const res = await yaraAPI.getYaraRule(payload.id_yararule)
                setYaraRuleContent(res.data.yararule_content ?? '')
                setOriginalContent(res.data.yararule_content ?? '')
                setYaraRuleName(payload.yararule_name ?? '')
                setYaraRuleDescription(payload.yararule_description ?? '')
            } catch (error) {
                setError('Failed to load the Yara rule content.')
            } finally {
                setLoading(false)
            }
        }
        fetchData()
    }, [payload.id_yararule])

    const modifyYaraRule = async () => {
        if (!/\brule\s+\S+\s*\{/.test(yaraRuleContent)) {
            setError('Rule content must contain a `rule <name> { ... }` block.')
            return
        }
        setSaving(true)
        setError('')
        try {
            const bodyformData = new FormData()
            bodyformData.append('yararule_content', yaraRuleContent)
            await yaraAPI.modifyYaraRule(payload.id_yararule, bodyformData)
            notification.show('Yara Rule updated', {autoHideDuration: 3000, severity: 'success'})
            onClose()
        } catch (error) {
            setError('Failed to modify the Yara rule.')
            notification.show('Error when modifying the Yara rule', {autoHideDuration: 3000, severity: 'error'})
        } finally {
            setSaving(false)
        }
    }

    const dirty = yaraRuleContent !== originalContent

    return (
        <Dialog fullWidth open={open} onClose={() => onClose()} maxWidth={'lg'}>
            <DialogTitle>Modify Yara rule — {yaraRuleName || payload.id_yararule}</DialogTitle>
            <DialogContent>
                <Stack direction={{ xs: 'column', md: 'row' }} spacing={3}>
                    <Stack spacing={2} sx={{ flex: 2 }}>
                        {error && <Alert severity="warning">{error}</Alert>}
                        <TextField
                            label="Rule name" fullWidth variant='standard'
                            disabled value={yaraRuleName}
                            helperText="Renaming a rule is not supported"
                        />
                        <TextField
                            label="Rule description" fullWidth variant='standard'
                            disabled value={yaraRuleDescription}
                        />
                        <TextField
                            label="Rule content" fullWidth variant='outlined'
                            multiline minRows={'12'}
                            disabled={loading}
                            value={yaraRuleContent}
                            onChange={(event: any) => setYaraRuleContent(event.currentTarget.value)}
                            slotProps={{ input: { sx: { fontFamily: 'monospace', fontSize: 13 } } }}
                        />
                        <Box>
                            {dirty && (
                                <Typography variant="caption" color="warning.main">
                                    Unsaved changes
                                </Typography>
                            )}
                        </Box>
                    </Stack>
                    <Box sx={{ flex: 1, minWidth: 260, p: 2, borderRadius: 1, bgcolor: 'action.hover' }}>
                        <YaraGuide />
                    </Box>
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={modifyYaraRule} variant="contained" disabled={loading || saving || !dirty}>
                    {saving ? 'Saving…' : 'Modify'}
                </Button>
                <Button onClick={() => onClose()}> Stop </Button>
            </DialogActions>
        </Dialog>
    )
}

export default function YaraRules(props: any) {
    const dialog = useDialogs()
    const notification = useNotifications()
    // ADMIN and ANALYST can manage YARA rules (VIEWER is read-only).
    const [role, roleLoading] = useUserRole()
    const canManage = role === 'ADMIN' || role === 'ANALYST'

    const [rules, setRules] = React.useState<YaraRule[]>([])
    const [loading, setLoading] = React.useState<boolean>(true)
    const [error, setError] = React.useState<string>('')

    const checkRules = React.useCallback(async () => {
        setLoading(true)
        setError('')
        try {
            const res = await yaraAPI.getYaraRules()
            // BACKEND CONTRACT: the list endpoint returns a pagination
            // envelope {total, offset, limit, rows} — rules live in .rows.
            setRules(res.data?.rows ?? [])
        } catch (e: any) {
            setError(e?.response?.status === 403
                ? 'Administrator or Analyst role required to check Yara rules.'
                : 'Failed to load Yara rules.')
        } finally {
            setLoading(false)
        }
    }, [])

    React.useEffect(() => {
        if (!roleLoading) checkRules()
    }, [roleLoading, checkRules])

    const onDeleteYaraRule = React.useCallback(
        (id: GridRowId) => async () => {
            try {
                await yaraAPI.deleteYaraRule(id)
                notification.show("Delete of Yara Rule", {autoHideDuration: 3000, severity: 'success'})
                await checkRules()
            } catch (e: any) {
                notification.show("Error when deleting the Yara Rule", {autoHideDuration: 3000, severity: 'error'})
            }
        }, [notification, checkRules]
    )

    const openAdd = async () => {
        await dialog.open(AddYaraRules)
        await checkRules()
    }

    const openDetails = async (id: string) => {
        const rule = rules.find(r => r.id_yararule === id)
        await dialog.open(YaraRuleDetails, {
            id_yararule: id,
            yararule_name: rule?.yararule_name,
            yararule_description: rule?.yararule_description,
        })
        await checkRules()
    }

    const columns: any = [
        {field: 'yararule_name', headerName: 'Yara Rule Name', flex: 1},
        {field: 'yararule_description', headerName: 'Description', flex: 1},
        {field: 'action', type: 'actions', getActions: (params: any) => canManage ? [
            <GridActionsCellItem
                icon={<Delete/>}
                label='Delete'
                onClick={onDeleteYaraRule(params.id)}
                key={'delete-yararule'}
            />,
            <GridActionsCellItem
                icon={<Edit/>}
                label='Details'
                key={'detail-yararules-' + params.id}
                onClick={() => openDetails(params.id)}
            />
        ] : []}
    ]

    function rowsId(row: any) {
        return row.id_yararule
    }

    return (
        <Accordion defaultExpanded>
            <AccordionSummary expandIcon={<ExpandMore />}>
                <Stack direction="row" spacing={1} alignItems="center">
                    <Rule fontSize="small" />
                    <Typography>Yara Rules</Typography>
                </Stack>
            </AccordionSummary>

            <AccordionDetails>
                {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

                {!roleLoading && !canManage && (
                    <Alert severity="info">
                        Yara rules management requires the Administrator or Analyst role.
                    </Alert>
                )}

                {canManage && (
                    <Stack spacing={2}>
                        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                            <Chip
                                icon={<Rule />}
                                label={loading ? 'Checking…' : `${rules.length} rule(s)`}
                                color={loading ? 'default' : (rules.length > 0 ? 'success' : 'warning')}
                                variant="outlined"
                            />
                        </Stack>

                        {!loading && rules.length === 0 && (
                            <Alert severity="warning">
                                No Yara rules installed yet. Click “Add Yara Rule”.
                            </Alert>
                        )}

                        <div style={{height: '400px', width: '100%'}}>
                            <DataGrid
                                columns={columns}
                                rows={rules}
                                getRowId={rowsId}
                                loading={loading}
                                initialState={{
                                    pagination: {paginationModel: {pageSize: 25}}
                                }}
                                showToolbar
                            />
                        </div>
                    </Stack>
                )}
            </AccordionDetails>

            <AccordionActions>
                <Button
                    onClick={checkRules}
                    disabled={!canManage || loading}
                    variant="outlined"
                    startIcon={<Refresh />}
                >
                    {loading ? 'Checking…' : 'Check rules'}
                </Button>
                <Button
                    onClick={openAdd}
                    disabled={!canManage || loading}
                    variant="contained"
                >
                    Add Yara Rule
                </Button>
            </AccordionActions>
        </Accordion>
    )
}
