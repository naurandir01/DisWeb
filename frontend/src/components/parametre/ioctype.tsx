'use client'
import { Delete, ExpandMore, Refresh, Category } from '@mui/icons-material';
import {
    Accordion, AccordionActions, AccordionDetails, AccordionSummary,
    Alert, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
    DialogProps, Stack, TextField, Typography,
} from '@mui/material';
import { DataGrid, GridActionsCellItem, GridRowId } from '@mui/x-data-grid';
import { useDialogs, useNotifications } from '@toolpad/core';
import * as React from 'react';
import { iocAPI, IocType } from '../api/api';
import useIsAdmin from '../api/useIsAdmin';

function AddIOC({open, onClose = () => {}}: DialogProps) {
    const [newType, setNewType] = React.useState('')
    const [newTypeDescription, setNewTypeDescription] = React.useState('')
    const notification = useNotifications()

    const sendNewIOCType = async () => {
        try {
            const bodyformData = new FormData()
            bodyformData.append('ioc_type_value', newType)
            bodyformData.append('ioc_type_description', newTypeDescription)
            await iocAPI.addIOCType(bodyformData)
            notification.show("Adding a new IOC type " + newType, {autoHideDuration: 3000, severity: 'success'})
            onClose({}, 'backdropClick')
        } catch (error) {
            notification.show("Error when adding a new ioc type " + newType, {autoHideDuration: 3000, severity: 'error'})
        }
    }

    return (
        <Dialog fullWidth open={open} onClose={() => onClose({}, 'backdropClick')}>
            <DialogTitle>Add IOC TYPE</DialogTitle>
            <DialogContent>
                <TextField label="New Type" fullWidth variant='standard' value={newType} onChange={(event: any) => setNewType(event.currentTarget.value)} />
                <TextField label="Description" fullWidth variant='standard' value={newTypeDescription} onChange={(event: any) => setNewTypeDescription(event.currentTarget.value)} />
            </DialogContent>
            <DialogActions>
                <Button onClick={sendNewIOCType}> Ajouter </Button>
                <Button onClick={() => onClose({}, 'backdropClick')}> Annuler </Button>
            </DialogActions>
        </Dialog>
    )
}

export default function IocTypes(props: any) {
    const dialog = useDialogs()
    const notification = useNotifications()
    const [isAdmin, isAdminLoading] = useIsAdmin()

    const [types, setTypes] = React.useState<IocType[]>([])
    const [loading, setLoading] = React.useState<boolean>(true)
    const [error, setError] = React.useState<string>('')

    const checkTypes = React.useCallback(async () => {
        setLoading(true)
        setError('')
        try {
            const res = await iocAPI.getIOCtypes()
            setTypes(res.data ?? [])
        } catch (e: any) {
            setError(e?.response?.status === 403
                ? 'Administrator role required to check IOC types.'
                : 'Failed to load IOC types.')
        } finally {
            setLoading(false)
        }
    }, [])

    React.useEffect(() => {
        if (!isAdminLoading) checkTypes()
    }, [isAdminLoading, checkTypes])

    const onDeleteType = React.useCallback(
        (id: GridRowId) => async () => {
            try {
                await iocAPI.deleteIOCType(id)
                notification.show("Deletion of the IOC Type", {autoHideDuration: 3000, severity: 'success'})
                await checkTypes()
            } catch (e: any) {
                notification.show("Error when deleting the IOC Type", {autoHideDuration: 3000, severity: 'error'})
            }
        }, [notification, checkTypes]
    )

    const openAdd = async () => {
        await dialog.open(AddIOC)
        await checkTypes()
    }

    const columns: any = [
        {field: 'ioctype_value', headerName: 'IOC Type', flex: 1},
        {field: 'ioctype_description', headerName: 'Description', flex: 1},
        {field: 'action', type: 'actions', getActions: (params: any) => isAdmin ? [
            <GridActionsCellItem
                icon={<Delete/>}
                label='Delete'
                onClick={onDeleteType(params.id)}
                key={'delete-ioc_type'}
            />
        ] : []}
    ]

    function rowsId(row: any) {
        return row.id_ioctype
    }

    return (
        <Accordion defaultExpanded>
            <AccordionSummary expandIcon={<ExpandMore />}>
                <Stack direction="row" spacing={1} alignItems="center">
                    <Category fontSize="small" />
                    <Typography>IoC Type</Typography>
                </Stack>
            </AccordionSummary>

            <AccordionDetails>
                {error && <Alert severity="warning" sx={{ mb: 2 }}>{error}</Alert>}

                {!isAdminLoading && !isAdmin && (
                    <Alert severity="info">
                        IOC type management requires the Administrator role.
                    </Alert>
                )}

                {isAdmin && (
                    <Stack spacing={2}>
                        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                            <Chip
                                icon={<Category />}
                                label={loading ? 'Checking…' : `${types.length} type(s)`}
                                color={loading ? 'default' : (types.length > 0 ? 'success' : 'warning')}
                                variant="outlined"
                            />
                        </Stack>

                        {!loading && types.length === 0 && (
                            <Alert severity="warning">
                                No IOC types installed yet. Click “Add new IOC TYPE”.
                            </Alert>
                        )}

                        <div style={{height: '400px', width: '100%'}}>
                            <DataGrid
                                columns={columns}
                                rows={types}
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
                    onClick={checkTypes}
                    disabled={!isAdmin || loading}
                    variant="outlined"
                    startIcon={<Refresh />}
                >
                    {loading ? 'Checking…' : 'Check types'}
                </Button>
                <Button
                    onClick={openAdd}
                    disabled={!isAdmin || loading}
                    variant="contained"
                >
                    Add new IOC TYPE
                </Button>
            </AccordionActions>
        </Accordion>
    )
}
