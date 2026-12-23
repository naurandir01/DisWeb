// frontend/src/components/errorboundary.tsx
/**
 * RELIABILITY (#8 of the review): React had no error boundaries — any
 * render-time exception (bad shape in an API payload, a property off a
 * Meili doc) unmounted the whole tree and left a white page with no
 * message. Class components are still the only way to catch render
 * errors, hence the lone class in the codebase.
 *
 * Two layers:
 *  - <ErrorBoundary fullscreen> wraps the router in main.tsx;
 *  - <ErrorBoundary> wraps risky subtrees (datagrids, artefact pages).
 */
import * as React from 'react';
import { Box, Button, Paper, Typography } from '@mui/material';
import RefreshIcon from '@mui/icons-material/Refresh';
import HomeIcon from '@mui/icons-material/Home';

type Props = { children: React.ReactNode; fullscreen?: boolean };
type State = { error: Error | null };

export default class ErrorBoundary extends React.Component<Props, State> {
    state: State = { error: null };

    static getDerivedStateFromError(error: Error): State {
        return { error };
    }

    componentDidCatch(error: Error, info: React.ErrorInfo) {
        // eslint-disable-next-line no-console
        console.error('[ErrorBoundary]', error, info.componentStack);
    }

    private reset = () => this.setState({ error: null });

    render() {
        if (!this.state.error) return this.props.children;

        const actions = (
            <>
                <Button startIcon={<RefreshIcon />} onClick={this.reset} variant="contained">
                    Try again
                </Button>
                <Button startIcon={<HomeIcon />} onClick={() => { window.location.href = '/'; }} variant="outlined">
                    Back to dashboard
                </Button>
            </>
        );

        if (this.props.fullscreen) {
            return (
                <Box sx={{ height: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <Paper elevation={3} sx={{ p: 4, maxWidth: 480, display: 'flex', flexDirection: 'column', gap: 2 }}>
                        <Typography variant="h6">Something went wrong</Typography>
                        <Typography variant="body2" color="text.secondary">
                            An unexpected error occurred while rendering this page. The error has been
                            logged in the browser console — report it with the stack trace.
                        </Typography>
                        <Box sx={{ display: 'flex', gap: 1 }}>{actions}</Box>
                    </Paper>
                </Box>
            );
        }
        // Embedded boundary: keep the surrounding layout (sidebar…) alive.
        return (
            <Paper elevation={0} sx={{ p: 3, m: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
                <Typography variant="subtitle1">This panel failed to render</Typography>
                <Typography variant="body2" color="text.secondary">{String(this.state.error)}</Typography>
                <Box sx={{ display: 'flex', gap: 1 }}>{actions}</Box>
            </Paper>
        );
    }
}
