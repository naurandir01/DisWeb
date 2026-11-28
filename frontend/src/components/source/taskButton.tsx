// frontend/src/components/source/taskButton.tsx
'use client'
import * as React from 'react';
import { Button, CircularProgress, Stack, Tooltip } from '@mui/material';
import { useNotifications } from '@toolpad/core';
import API from "../api/axios"
import { CheckCircle, Error, NotStarted } from '@mui/icons-material';
import { useTaskStatus } from '../parametre/usetaskstatus';

export default function TaskButton(props: any){
    const notification = useNotifications()
    const [isLaunching, setIsLaunching] = React.useState(false)

    // PHASE 2: push-first status via the shared hook (was a bespoke 5s loop)
    const { status: taskStatus, markPending } = useTaskStatus(props.id, props.task.type)

    const executeTask = async () => {
        if (taskStatus === 'PENDING' || taskStatus === 'SUCCESS' || isLaunching) return
        setIsLaunching(true)
        try {
            await API.get('/sources/' + props.id + '/' + props.task.type)
            notification.show('Task "' + props.task.name + '" launched',
                {autoHideDuration: 3000, severity: 'success'})
            markPending()
        } catch (error) {
            console.error('Error starting the task ' + props.task.type, error)
            notification.show('Failed to start task "' + props.task.name + '"',
                {autoHideDuration: 3000, severity: 'error'})
        } finally {
            setIsLaunching(false)
        }
    }

    return (
        <Stack direction="row" spacing={1.5} alignItems="center">
            <Button
                variant="contained" color="primary"
                onClick={executeTask} key={props.task.type}
                // FAILED was permanently locked — retry is allowed
                disabled={taskStatus === 'PENDING' || taskStatus === 'SUCCESS' || isLaunching}
                loading={taskStatus === 'PENDING' || isLaunching}
                loadingPosition="start"
            >
                {props.task.name} Plugin
            </Button>
            <Tooltip title={
                taskStatus === 'NOT FOUND' ? 'Not started yet'
                : taskStatus === 'PENDING' ? 'Running…'
                : taskStatus === 'SUCCESS' ? 'Completed'
                : taskStatus === 'FAILED' ? 'Failed — you can retry'
                : ''
            }>
                <span>
                    {taskStatus === 'NOT FOUND' ?
                        <NotStarted fontSize="large" color="primary" />
                    : taskStatus === 'PENDING' ?
                        <CircularProgress size={24}/>
                    : taskStatus === 'SUCCESS' ?
                        <CheckCircle fontSize="large" color="success" />
                    : taskStatus === 'FAILED' ?
                        <Error fontSize="large" color="error"/>
                    : null}
                </span>
            </Tooltip>
        </Stack>
    )
}
