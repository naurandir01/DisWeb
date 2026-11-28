// frontend/src/components/parametre/userealtime.tsx
'use client'
import * as React from 'react';
import Cookies from 'js-cookie';

/**
 * Single WebSocket connection for the whole app, mounted in the dashboard
 * layout. Subscribers register handlers; the hook manages:
 * - auth (JWT from the access_token cookie, ?token= query param)
 * - automatic reconnection with exponential backoff (1s..30s, capped)
 * - graceful degradation: callers simply see no events if the socket is
 *   down (the 5s polling paths keep working as a fallback)
 * - connection state exposed via a tiny subscription, so fallback logic
 *   (useTaskStatus) can switch between push and polling
 *
 * Message shape (matching back/consumers.py EventsConsumer):
 *   { type: "task_finished" | "task_failed" | "integrity_alert",
 *     payload: {...} }
 */

export interface RealtimeMessage {
    type: string;
    payload: Record<string, any>;
}

export type ConnectionListener = (connected: boolean) => void;

type Handler = (msg: RealtimeMessage) => void;

const handlers = new Set<Handler>();
const connListeners = new Set<ConnectionListener>();
let socket: WebSocket | null = null;
let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
let attempt = 0;
let instanceCount = 0;
let isConnected = false;

function notifyConn(connected: boolean) {
    isConnected = connected;
    connListeners.forEach(l => {
        try { l(connected) } catch { /* isolated */ }
    });
}

function connect() {
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
        return;
    }
    const token = Cookies.get('access_token');
    if (!token) return;   // not logged in — nothing to do

    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    socket = new WebSocket(`${proto}//${window.location.host}/ws/events/?token=${encodeURIComponent(token)}`);

    socket.onopen = () => { attempt = 0; notifyConn(true) };

    socket.onmessage = (ev) => {
        try {
            const msg: RealtimeMessage = JSON.parse(ev.data);
            handlers.forEach(h => {
                try { h(msg) } catch { /* one broken handler must not kill the rest */ }
            });
        } catch {
            // malformed frame — ignore
        }
    };

    socket.onclose = () => {
        notifyConn(false);
        // Reconnect loop only while at least one component listens
        if (instanceCount > 0) {
            attempt = Math.min(attempt + 1, 5);
            reconnectTimer = setTimeout(connect, Math.min(1000 * 2 ** attempt, 30000));
        }
    };
    socket.onerror = () => socket?.close();
}

function disconnect() {
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    attempt = 0;
    if (socket) {
        socket.onclose = null;   // break the reconnect loop
        socket.close();
        socket = null;
    }
    notifyConn(false);
}

export function useRealtime(handler: Handler) {
    // Stable handler identity: callers should memoize with useCallback;
    // a plain inline function still works (re-subscribes each render, cheap).
    React.useEffect(() => {
        handlers.add(handler);
        instanceCount += 1;
        connect();

        return () => {
            handlers.delete(handler);
            instanceCount -= 1;
            if (instanceCount === 0) disconnect();
        };
    }, [handler]);
}

/** Subscribe to connection state changes (for push/polling fallback logic). */
export function useRealtimeConnection(listener: ConnectionListener) {
    React.useEffect(() => {
        connListeners.add(listener);
        listener(isConnected);   // current state immediately
        return () => { connListeners.delete(listener) };
    }, [listener]);
}
