// frontend/src/components/ui/resizablearea.tsx
'use client'
import * as React from 'react';
import { Box, Stack, Typography } from '@mui/material';
import DragHandleIcon from '@mui/icons-material/DragHandle';

/**
 * Vertical drag-resize for a fixed-height area (DataGrids, panes…).
 *
 * Renders the children inside a div whose height the user can change by
 * dragging the small handle underneath. Heights are stored in
 * localStorage keyed by `storageKey` so each page keeps its own height
 * across reloads. Keyboard accessible: the handle is a slider
 * (arrow keys change the height) and lives in the tab order.
 *
 * No external dependency: pointer events only.
 */
export function ResizableArea({
    defaultHeight, minHeight = 200, maxHeight, storageKey, children, ariaLabel,
}: {
    defaultHeight: number;
    minHeight?: number;
    /** Absolute px cap (optional). Defaults to viewport height - 160px. */
    maxHeight?: number;
    /** Unique key per usage site so heights persist independently. */
    storageKey: string;
    children: React.ReactNode;
    ariaLabel?: string;
}) {
    const cap = maxHeight ?? (typeof window !== 'undefined' ? window.innerHeight - 160 : 1200);
    const initial = (() => {
        const stored = Number(localStorage.getItem(storageKey));
        if (Number.isFinite(stored) && stored >= minHeight && stored <= cap) return stored;
        return defaultHeight;
    })();

    const [height, setHeight] = React.useState(initial);
    const [dragging, setDragging] = React.useState(false);
    const startY = React.useRef(0);
    const startH = React.useRef(0);

    const onPointerDown = (e: React.PointerEvent) => {
        startY.current = e.clientY;
        startH.current = height;
        setDragging(true);
        (e.target as HTMLElement).setPointerCapture(e.pointerId);
    };

    React.useEffect(() => {
        if (!dragging) return
        const onMove = (e: PointerEvent) => {
            e.preventDefault();
            const next = Math.min(cap, Math.max(minHeight, startH.current + (e.clientY - startY.current)));
            setHeight(next);
        };
        const stop = () => setDragging(false);
        window.addEventListener('pointermove', onMove);
        window.addEventListener('pointerup', stop);
        window.addEventListener('pointercancel', stop);
        return () => {
            window.removeEventListener('pointermove', onMove);
            window.removeEventListener('pointerup', stop);
            window.removeEventListener('pointercancel', stop);
        };
    }, [dragging, cap, minHeight]);

    // Persist on drag end (not each move — avoid localStorage churn)
    React.useEffect(() => {
        if (!dragging) localStorage.setItem(storageKey, String(height));
    }, [dragging]);  // eslint-disable-line react-hooks/exhaustive-deps

    return (
        <Stack sx={{ width: '100%' }}>
            <div style={{ height, minHeight, overflow: 'hidden' }}>
                {children}
            </div>
            <Box
                role="slider"
                aria-label={ariaLabel ?? 'Resize area'}
                aria-valuenow={Math.round(height)}
                aria-valuemin={minHeight}
                aria-valuemax={cap}
                tabIndex={0}
                onPointerDown={onPointerDown}
                onKeyDown={(e) => {
                    if (e.key === 'ArrowUp') setHeight(h => Math.max(minHeight, h - 24));
                    if (e.key === 'ArrowDown') setHeight(h => Math.min(cap, h + 24));
                }}
                sx={{
                    alignSelf: 'center',
                    cursor: 'ns-resize',
                    touchAction: 'none',
                    px: 4, py: 0.25,
                    borderRadius: 1,
                    color: dragging ? 'primary.main' : 'text.disabled',
                    bgcolor: dragging ? 'action.hover' : 'transparent',
                    '&:hover': { color: 'text.secondary', bgcolor: 'action.hover' },
                    '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
                }}
            >
                <DragHandleIcon fontSize="small" />
            </Box>
        </Stack>
    );
}
