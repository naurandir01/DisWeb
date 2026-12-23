// frontend/src/components/case/customtoolbarcase.tsx
'use client'
import * as React from 'react';
import { Button } from '@mui/material';
import { PageHeaderToolbar, useDialogs, useNotifications, useSessionStorageState } from '@toolpad/core';
import { caseAPI } from '../api/api';
import useIsAdmin from '../api/useIsAdmin';
import { CaseDialog } from './casedialog';

export default function CustomToolBar(){
    const dialog = useDialogs()
    const [isAdmin] = useIsAdmin()

    const onClick = async () => {
        // Real structured form (name + description, client-side validation
        // mirroring the backend rules) instead of a bare prompt() that sent
        // an empty description.
        await dialog.open(CaseDialog)
    }

    return (
        <PageHeaderToolbar>
            {/* RBAC parity: backend refuses case creation to non-admins,
                hide the button rather than letting it 403 */}
            {isAdmin && (
                <Button variant='outlined' onClick={onClick}>
                    ADD NEW CASE
                </Button>
            )}
        </PageHeaderToolbar>
    )
}
