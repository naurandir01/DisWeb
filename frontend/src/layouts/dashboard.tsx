import * as React from 'react';
import { Outlet, Navigate, useLocation, useNavigate } from 'react-router';
import { DashboardLayout, ThemeSwitcher } from '@toolpad/core/DashboardLayout';
import { PageContainer } from '@toolpad/core/PageContainer';
import { useSession } from '../SessionContext';
import { Avatar, Badge, Box, Chip, Divider, IconButton, ListItemIcon, ListItemText, Menu, MenuItem, Stack, Tooltip, Typography } from '@mui/material';
import { useDialogs, useSessionStorageState, useNotifications } from '@toolpad/core';
import { BugReport, Logout, Person } from '@mui/icons-material';
import { IocDialog } from '../components/ioc/addioc';
import API, { subscribeApiErrors } from '../components/api/axios'
import Cookies from 'js-cookie';
import { useRealtime, RealtimeMessage } from '../components/parametre/userealtime';

export default function Layout() {
  const { session } = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const [currentCas,setCurrentCas] = useSessionStorageState('cas','')
  const [ioctypes,setIocTypes] = useSessionStorageState('ioctypes','')
  const dialog = useDialogs()
  const addIoc = IocDialog

  // User menu (the default Toolpad Account menu was previously REPLACED by
  // the custom toolbarActions slot — hence no avatar / no sign-out at all)
  const [anchorEl, setAnchorEl] = React.useState<HTMLElement | null>(null)
  // Position-based anchoring: the toolbar button is re-created by Toolpad on
  // each render, so an element-ref anchor can become stale and drop the menu
  // at the top-left corner. A computed position never goes stale.
  const [menuPos, setMenuPos] = React.useState<{left: number, top: number} | null>(null)
  const [me, setMe] = React.useState<{username: string, role: string} | null>(null)

  React.useEffect(() => {
    (async () => {
      try {
        const res = await API.get('/users/me/')
        setMe({username: res.data.username, role: res.data.role})
      } catch {
        setMe(null)
      }
    })()
  }, [])

  const handleSignOut = React.useCallback(() => {
    // Best-effort server-side blacklist of the refresh token, THEN purge
    // cookies (fire-and-forget: logout must succeed even offline)
    API.post('/logout/', {refresh: Cookies.get('refresh_token')}).catch(() => {})
    Cookies.remove('access_token')
    Cookies.remove('refresh_token')
    setAnchorEl(null)
    navigate('/sign-in')
  }, [navigate])

  // REALTIME: single connection for the whole app — task lifecycle
  // notifications for everyone, integrity mismatch alerts for admins.
  const notifications = useNotifications();

  // BADGE: unread critical alerts (integrity mismatches + failed analyses).
  // Cleared when the user opens the menu (they saw them via snackbars too).
  const [unreadAlerts, setUnreadAlerts] = React.useState<{key: string, label: string}[]>([])
  const seenKeysRef = React.useRef<Set<string>>(new Set())

  const onRealtimeMessage = React.useCallback((msg: RealtimeMessage) => {
      if (msg.type === 'task_finished') {
          const p = msg.payload;
          notifications.show(
              `Analysis "${p.task_type}" completed`,
              { severity: 'success', autoHideDuration: 5000, key: `task-${p.task_id}` },
          );
      } else if (msg.type === 'task_failed') {
          const p = msg.payload;
          notifications.show(
              `Analysis "${p.task_type}" FAILED`,
              { severity: 'error', autoHideDuration: 10000, key: `taskfail-${p.task_id}` },
          );
          if (!seenKeysRef.current.has(`taskfail-${p.task_id}`)) {
              seenKeysRef.current.add(`taskfail-${p.task_id}`)
              setUnreadAlerts(prev => [...prev, {
                  key: `taskfail-${p.task_id}`,
                  label: `Analysis "${p.task_type}" failed`,
              }])
          }
      } else if (msg.type === 'integrity_alert') {
          const p = msg.payload;
          notifications.show(
              `⚠ INTEGRITY MISMATCH on source "${p.source_name || p.source_id}" — the evidence file no longer matches its recorded hash`,
              { severity: 'error', autoHideDuration: 0, key: `integrity-${p.source_id}` },
          );
          if (!seenKeysRef.current.has(`integrity-${p.source_id}`)) {
              seenKeysRef.current.add(`integrity-${p.source_id}`)
              setUnreadAlerts(prev => [...prev, {
                  key: `integrity-${p.source_id}`,
                  label: `Integrity mismatch — ${p.source_name || p.source_id}`,
              }])
          }
      }
  }, [notifications]);

  // GLOBAL API ERROR TOAST: server-side (5xx) and network failures from any
  // request in the app surface as a snackbar here (expected 4xx outcomes are
  // handled contextually by the calling page).
  React.useEffect(() => {
    return subscribeApiErrors((message: string) => {
      notifications.show(message, { severity: 'error', autoHideDuration: 5000, key: 'api-error' })
    })
  }, [notifications])

  useRealtime(onRealtimeMessage);

  const openMenu = (e: React.MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    setMenuPos({left: r.left + window.scrollX, top: r.bottom + window.scrollY})
    setAnchorEl(e.currentTarget)
  }

  function caseDiplay(){
    // DEFENSIVE: parse once, protected — a corrupted 'cas' entry crashed
    // the sidebar render.
    let caseName: string | null = null
    try { caseName = JSON.parse(currentCas || '{}').case_name ?? null } catch { /* corrupted */ }
    return(
      <Stack direction='row' spacing={1} alignItems="center">
        <Chip label={caseName === null ? "SELECT A CASE" : "CASE: " + caseName}/>
        <Tooltip title="ADD IOC">
          <IconButton onClick={()=>dialog.open(addIoc)}>
            <BugReport/>
          </IconButton>
        </Tooltip>
        <ThemeSwitcher/>
        <Tooltip title={me ? `${me.username} (${me.role})` : 'Account'}>
          <IconButton onClick={openMenu} size="small" sx={{ml: 1}}>
            <Badge
              badgeContent={unreadAlerts.length}
              color="error"
              overlap="circular"
              invisible={unreadAlerts.length === 0}
            >
              <Avatar sx={{width: 32, height: 32}}>
                {me?.username?.charAt(0).toUpperCase() ?? <Person fontSize="small"/>}
              </Avatar>
            </Badge>
          </IconButton>
        </Tooltip>
      </Stack>
    )
  }

  const userMenu = (
    <Menu
      anchorPosition={menuPos !== null
        ? {left: menuPos.left, top: menuPos.top}
        : undefined}
      anchorReference="anchorPosition"
      open={menuPos !== null}
      onClose={() => {
        setMenuPos(null)
        setAnchorEl(null)
        // Opening the menu acknowledges the alerts (snackbars were shown
        // anyway; the badge is a reminder until looked at)
        setUnreadAlerts([])
      }}
      anchorOrigin={{horizontal: 'right', vertical: 'bottom'}}
      transformOrigin={{horizontal: 'right', vertical: 'top'}}
    >
      {me && (
        <Box sx={{px: 2, py: 1}}>
          <Typography variant="body2" sx={{fontWeight: 600}}>{me.username}</Typography>
          <Typography variant="caption" color="text.secondary">{me.role}</Typography>
        </Box>
      )}
      <Divider/>
      {unreadAlerts.length > 0 && (
        <Box sx={{px: 2, py: 0.5}}>
          <Typography variant="caption" color="error" sx={{fontWeight: 600}}>
            {unreadAlerts.length} unread alert{unreadAlerts.length > 1 ? 's' : ''}
          </Typography>
        </Box>
      )}
      {unreadAlerts.slice(-5).reverse().map(a => (
        <MenuItem key={a.key} dense disabled sx={{opacity: 1}}>
          <ListItemText primary={a.label} primaryTypographyProps={{variant: 'caption', color: 'error'}}/>
        </MenuItem>
      ))}
      {unreadAlerts.length > 0 && <Divider/>}
      <MenuItem onClick={handleSignOut}>
        <ListItemIcon><Logout fontSize="small"/></ListItemIcon>
        Sign out
      </MenuItem>
    </Menu>
  )

  if (!session) {
    // Add the `callbackUrl` search parameter
    const redirectTo = `/sign-in?callbackUrl=${encodeURIComponent(location.pathname)}`;

    return <Navigate to={redirectTo} replace />;
  }



  return (
    <DashboardLayout slots={{toolbarActions:caseDiplay}} sx={{maxWidth:'inherit'}}>
      {userMenu}
      {/* <PageContainer sx={{margin:'0px',maxWidth:'inherit'}}>
        <Outlet />
      </PageContainer> */}
       <Outlet />
    </DashboardLayout>
  );
}
