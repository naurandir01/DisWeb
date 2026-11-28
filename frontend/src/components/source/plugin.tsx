// frontend/src/components/source/plugin.tsx
'use client'
import { Button, Tooltip } from '@mui/material';
import * as React from 'react';
import { CheckCircle, Error, NotStarted } from '@mui/icons-material';
import { useNotifications } from '@toolpad/core';
import { artefactAPI } from '../api/api';
import { useTaskStatus } from '../parametre/usetaskstatus';
import type { TaskStatus } from '../parametre/usetaskstatus';

export default function Plugin(props: any){
    const source = props.source
    const plugin = props.plugin
    const notification = useNotifications()
    const [isLaunching, setIsLaunching] = React.useState(false)

    // PHASE 2: push-first status (single fetch at mount, WebSocket events
    // thereafter, 5s polling only while the WS is down)
    const onStatusChangeRef = React.useRef(props.onStatusChange)
    onStatusChangeRef.current = props.onStatusChange

    const { status: pluginStatus, markPending } = useTaskStatus(
        source.id_source, plugin.name,
        { onDataReady: () => onStatusChangeRef.current?.('SUCCESS') },
    )

    // propagate status transitions upward (Plugins dialog counters)
    React.useEffect(() => {
        onStatusChangeRef.current?.(pluginStatus as TaskStatus)
    }, [pluginStatus])

    const onClickNotRun = async () => {
        // Guard: no double-launch while a request is in flight or the task
        // is already queued (previously a second click spawned duplicates)
        if (pluginStatus === 'PENDING' || isLaunching) return
        if (pluginStatus === 'SUCCESS') return   // already done — nothing to run

        setIsLaunching(true)
        try {
            await artefactAPI.runSourceArtefactPlugin(source.id_source, plugin.name)
            notification.show('Plugin ' + plugin.name + ' launched', {autoHideDuration: 3000, severity: 'info'})
            markPending()
        } catch {
            notification.show('Failed to launch plugin ' + plugin.name, {autoHideDuration: 3000, severity: 'error'})
        } finally {
            setIsLaunching(false)
        }
    }

  return (
        <Tooltip title={plugin.doc ?? plugin.name}>
            <Button
                endIcon={
                    pluginStatus === 'NOT FOUND' ?
                        <NotStarted fontSize="large" color="primary" />
                    : pluginStatus === 'SUCCESS' ?
                        <CheckCircle fontSize="large" color="success" />
                    : pluginStatus === 'FAILED' ?
                        <Error fontSize="large" color="error"/>
                    : null
                }
                loading={pluginStatus === 'PENDING' || isLaunching}
                loadingPosition='end'
                onClick={onClickNotRun}
                // FAILED stays clickable to retry; NOT FOUND launches; SUCCESS inert
                disabled={pluginStatus === 'SUCCESS'}
                color={pluginStatus === 'PENDING' ? 'primary'
                    : pluginStatus === 'SUCCESS' ? 'success'
                    : pluginStatus === 'FAILED' ? 'error'
                    : 'inherit'}
            >
                {plugin.name}
            </Button>
        </Tooltip>
    )
}
