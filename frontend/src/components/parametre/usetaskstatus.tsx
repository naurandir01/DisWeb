// frontend/src/components/parametre/usetaskstatus.tsx
'use client'
import * as React from 'react';
import { taskAPI } from '../api/api';
import { useRealtime, useRealtimeConnection, RealtimeMessage } from './userealtime';

/**
 * Shared task-status hook (PHASE 2 of the realtime migration).
 *
 * Behaviour:
 * - one fetch of the current status at mount (truth on page load);
 * - while the WebSocket is CONNECTED: NO polling loop — the
 *   task_finished/task_failed event (matched on source_id + task_type)
 *   drives the status transition and fires onDataReady so the component
 *   reloads its data exactly when the analysis completes;
 * - while the WebSocket is DOWN: the historical 5s polling loop resumes
 *   automatically (same semantics as before phase 2).
 *
 * Replaces the seven near-identical polling loops previously duplicated
 * across artefactdatagrid/event/hayabusa/plugin/taskButton/yaradatagrid.
 */

export type TaskStatus = 'NOT FOUND' | 'PENDING' | 'SUCCESS' | 'FAILED';

interface Options {
    /** Called once when the task reaches SUCCESS (after a push event, a
     *  polling tick, or at mount if notifyReadyAtMount). The component
     *  reloads its data here. */
    onDataReady?: () => void;
    /** Fire onDataReady at mount when the task is already SUCCESS.
     *  Default false: components fetch their data independently at mount. */
    notifyReadyAtMount?: boolean;
}

export function useTaskStatus(sourceId: string, taskType: string, options?: Options) {
    const { onDataReady, notifyReadyAtMount = false } = options ?? {}

    const [status, setStatus] = React.useState<TaskStatus>('NOT FOUND')
    const [wsUp, setWsUp] = React.useState(false)
    const [reloadTick, setReloadTick] = React.useState(0)   // bump = re-fetch status now
    const mountedRef = React.useRef(true)
    const readyFiredRef = React.useRef(false)

    React.useEffect(() => {
        mountedRef.current = true
        return () => { mountedRef.current = false }
    }, [])

    const fireReady = React.useCallback(() => {
        if (mountedRef.current && !readyFiredRef.current) {
            readyFiredRef.current = true
            onDataReady?.()
        }
    }, [onDataReady])

    // -- 1. Initial fetch (re-run on reloadTick: after launching a task) --
    React.useEffect(() => {
        let cancelled = false
        ;(async () => {
            try {
                const res = await taskAPI.getSourceTask(sourceId, taskType)
                if (cancelled) return
                const next: TaskStatus = res.data.task_status ?? 'NOT FOUND'
                setStatus(next)
                if (notifyReadyAtMount && (next === 'SUCCESS' || next === 'FAILED')) {
                    readyFiredRef.current = true
                    onDataReady?.()
                }
            } catch (e) {
                console.error('Error fetching task ' + taskType, e)
            }
        })()
        return () => { cancelled = true }
    }, [sourceId, taskType, reloadTick])   // eslint-disable-line react-hooks/exhaustive-deps

    // -- 2. PUSH path: react to matching realtime events -------------------
    const onMessage = React.useCallback((msg: RealtimeMessage) => {
        const p = msg.payload ?? {}
        if (p.source_id !== String(sourceId) || p.task_type !== taskType) return
        if (msg.type === 'task_finished') {
            setStatus('SUCCESS')
            fireReady()
        } else if (msg.type === 'task_failed') {
            setStatus('FAILED')
        }
    }, [sourceId, taskType, fireReady])

    useRealtime(onMessage)

    // -- 3. Connection state (decides push-only vs polling fallback) -------
    const onConn = React.useCallback((connected: boolean) => {
        setWsUp(connected)
    }, [])
    useRealtimeConnection(onConn)

    // -- 4. POLLING fallback: only while the WebSocket is disconnected -----
    React.useEffect(() => {
        if (wsUp) return                    // push handles it — no polling
        if (status === 'SUCCESS' || status === 'FAILED') return

        let cancelled = false
        let timer: ReturnType<typeof setTimeout>
        const tick = async () => {
            try {
                const res = await taskAPI.getSourceTask(sourceId, taskType)
                if (cancelled) return
                const next: TaskStatus = res.data.task_status ?? 'NOT FOUND'
                setStatus(next)
                if (next === 'SUCCESS' || next === 'FAILED') {
                    if (next === 'SUCCESS') fireReady()
                    return   // terminal — stop the loop
                }
            } catch (e) {
                console.error('Error polling task ' + taskType, e)
            }
            if (!cancelled) timer = setTimeout(tick, 5000)
        }
        timer = setTimeout(tick, 1000)
        return () => { cancelled = true; clearTimeout(timer) }
    }, [wsUp, status, sourceId, taskType, fireReady])

    /** After launching a task: reflect PENDING and re-check (covers the
     *  WS-down case where the polling loop must restart). */
    const markPending = React.useCallback(() => {
        readyFiredRef.current = false
        setStatus('PENDING')
        setReloadTick(t => t + 1)
    }, [])

    return { status, markPending, reload: () => setReloadTick(t => t + 1) } as const
}
