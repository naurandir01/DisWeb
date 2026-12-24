import axios from "axios";
import Cookies from "js-cookie";

const api = axios.create({
    baseURL: '/api',
    headers: {
        'Content-Type': 'application/json',
    },
});
// --- JWT authentication (sprint 1) ---

// Inject the JWT access token in every request
api.interceptors.request.use((config) => {
    // Legacy callers already use '/api/...' absolute paths while this
    // instance has baseURL '/api'. Normalize to avoid '/api/api/...'.
    if (config.url && config.url.startsWith('/api/')) {
        config.url = config.url.slice(4);
    }
    const token = Cookies.get('access_token');
    if (token) config.headers.Authorization = `Bearer ${token}`;
    return config;
});

// --- GLOBAL API ERROR NOTIFICATION BUS ---
// The axios interceptors live outside React (api.tsx is a module), so
// components subscribe here to display a toast for unexpected failures.
// Only server-side (5xx) and network failures are published: 401 is handled
// by the refresh flow, and 400/403/404/409 are expected, page-handled
// outcomes that already show their own contextual message (publishing them
// here too would double-notify).

type ApiErrorListener = (message: string) => void;
const errorListeners = new Set<ApiErrorListener>();

export function subscribeApiErrors(listener: ApiErrorListener): () => void {
    errorListeners.add(listener);
    return () => { errorListeners.delete(listener) };
}

function publishApiError(message: string) {
    errorListeners.forEach(l => {
        try { l(message) } catch { /* one broken listener must not break the rest */ }
    });
}

// On 401: refresh the expired access token once, then replay the request
api.interceptors.response.use(undefined, async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && !original._retry) {
        original._retry = true;
        const refresh = Cookies.get('refresh_token');
        if (refresh) {
            const res = await axios.post('/api/token/refresh/', { refresh });
            Cookies.set('access_token', res.data.access);
            // SIMPLE_JWT has ROTATE_REFRESH_TOKENS=True
            Cookies.set('refresh_token', res.data.refresh);
            return api(original);
        }
    }
    const status = error.response?.status;
    if (status === undefined) {
        publishApiError('Network error: the server could not be reached.');
    } else if (status >= 500) {
        publishApiError(`Server error (${status}) on ${original?.url}.`);
    }
    return Promise.reject(error);
});



// Shared intercepted instance: injects the JWT on every request and
// refreshes it automatically on 401. Exported as default so legacy
// `import API from '../components/api/axios'` callers benefit from it too.
export default api;

export const caseAPI = {
    getCases : () => api.get('/cases/'),
    getCase : (id_case:any)=> api.get(`/cases/${id_case}/`),
    deleteCase : (id_case:any) => api.delete(`/cases/${id_case}/`),
    getCaseSources : (id_case:any) => api.get(`/cases/${id_case}/sources`),
    getCaseMeilliSettings: (id_case:any) => api.get(`/cases/${id_case}/meili`),
    addCase : (data:FormData,headers:any) => api.post('/cases/',data,headers),
    getCaseSourceNotLink : (id_case:any) => api.get(`/cases/${id_case}/sources/add`),
}

export const sourceAPI = {
    getSource : (id_source:any) => api.get(`/sources/${id_source}/`),
    getSources : () => api.get('/sources/'),
    deleteSource : (id_source:any) => api.delete(`/sources/${id_source}/`),
    addSource : (data:FormData) => api.post('/sources/',data,{headers:{'Content-Type':'multipart/form-data'}}),
}

export const artefactAPI = {
    getSourceArtefact:(id_source:any,artefact_name:any,params:any) => api.get(`/sources/${id_source}/artefacts/${artefact_name}/meilisearch`,params),
    getSourceRegistryKeys: (id_source:any,params:any)=> api.get(`/sources/${id_source}/registry/keys/`,params),
    getSourceRegistryValues: (id_source:any,params:any)=> api.get(`/sources/${id_source}/registry/values/`,params),
    getSourceRegistryDataGrid: (id_source:any,min:any,max:any,params:any)=> api.get(`/sources/${id_source}/registry/${min}/${max}`,params),
    getSourceRegistrySize: (id_source:any,params:any)=> api.get(`/sources/${id_source}/registry/size`,params),
    runSourceArtefactPlugin: (id_source:any,artefact_name:any) => api.get(`/sources/${id_source}/artefacts/${artefact_name}`),
    // Force a fresh run: purge old results + re-dispatch (generic plugins
    // and dedicated analyses alike) — POST /sources/{id}/relaunch/{type}
    relaunchPlugin: (id_source:any,task_type:any) => api.post(`/sources/${id_source}/relaunch/${task_type}/`),
    // SID -> account-name mapping from the `users` plugin records
    getUserMap: (id_source:any) => api.get(`/sources/${id_source}/users/map`),
}

// Windows SID pattern (S-1-5-21-…-RID); also matches well-known SIDs
// (S-1-5-18 SYSTEM, S-1-5-20 NETWORK SERVICE, S-1-1-0 Everyone…).
export const SID_RE = /\bS-1-\d+(?:-\d+)+\b/g

export const taskAPI = {
    getSourceTask: (id_source:any,task_name:any) => api.get(`/sources/${id_source}/tasks/${task_name}`),
    // Global task list (all sources/cases) — GET /api/tasks/?limit=200
    getTasks: (limit = 200) => api.get(`/tasks/`, { params: { limit } }),
    getTask: (id_task:any) => api.get(`/tasks/${id_task}/`),
    // CAPA static analysis (Mandiant) — one PE at a time
    launchCapa: (id_source:any, file_path:string) =>
        api.post(`/sources/${id_source}/capa/launch`, { file_path }),
    capaResults: (id_source:any, params?:{q?:string,file_path?:string,offset?:number,limit?:number}) =>
        api.get(`/sources/${id_source}/capa/results`, { params }),
    // Raw capa JSON report for one sample (regenerated server-side)
    capaReport: (id_source:any, file_path:string) =>
        api.get(`/sources/${id_source}/capa/report`,
                { params: { file_path }, responseType: 'blob' }),
}

export const fsAPI = {
    getFile : (id_source:any,file_path:any) => api.get(`/sources/${id_source}/fs/get_file?file_path=${file_path}`,{responseType:'blob'}),
    getFileHexdump : (id_source:any,file_path:any) => api.get(`/sources/${id_source}/fs/get_file_hexdump?file_path=${file_path}`),

}

export const iocAPI = {
    addIOC : (data:FormData) => api.post('/iocs/',data,{headers:{'Content-Type':'multipart/form-data'}}),
    getIOCtypes : () => api.get('/iocs_types/'),
    addIOCType : (data:FormData) => api.post('/iocs_types/',data,{headers:{'Content-Type':'multipart/form-data'}}),
    deleteIOCType : (id_type:any) => api.delete(`/iocs_types/${id_type}/`),

}

export const yaraAPI = {
    getYaraRules : () => api.get('/yara/'),
    deleteYaraRule : (id_yararule:any) => api.delete(`/yara/${id_yararule}/`),
    addYaraRule : (data:FormData) => api.post('/yara/',data,{headers:{'Content-Type':'multipart/form-data'}}),
    getYaraRule : (id_yararule:any) => api.get(`/yara/${id_yararule}/`),
    modifyYaraRule : (id_yararule:any,data:FormData) => api.post(`/yara/${id_yararule}/`,data,{headers:{'Content-Type':'multipart/form-data'}}),
    runYaraRuleOnSource : (id_source:any,id_yararule:any) => api.get(`/sources/${id_source}/yara/${id_yararule}/`),
    // Full YARA endpoint: launches the scan (or fetches results at size 0
    // once the task succeeded) — GET /sources/{id}/yara/{rule}/{size}
    runYaraScanOnSource : (id_source:any,id_yararule:any,size:any) => api.get(`/sources/${id_source}/yara/${id_yararule}/size/${size}`),
}

export const stixAPI = {
    // Export a case as a downloadable STIX 2.1 bundle (attachment)
    exportCaseBundle : (id_case:any) =>
        api.get(`/cases/${id_case}/stix/`, {responseType: 'blob'}),
    // List past exports (traceability of what left the platform)
    listExports : () => api.get('/stix/exports/'),
    // Admin-only purge of one export snapshot (audited server-side)
    deleteExport : (id_export:any) => api.delete(`/stix/exports/${id_export}/`),
    // Dry-run: preview importable/skipped object counts without writing
    validateBundle : (id_case:any, id_source:any, bundle:any) =>
        api.post('/stix/validate/', {id_case, id_source, bundle}),
    // Import: strict all-or-nothing, returns the created/duplicates/skipped report
    importBundle : (id_case:any, id_source:any, bundle:any) =>
        api.post('/stix/import/', {id_case, id_source, bundle}),
}

export const usersAPI = {
    getUsers : () => api.get('/users/'),
    createUser : (username:string,password:string,email:string,role:string) =>
        api.post('/users/',{username,password,email,role}),
    updateUser : (username:string,data:{role?:string, groups?:string[], is_active?:boolean, password?:string}) =>
        api.patch(`/users/${username}/`,data),
    deleteUser : (username:string) => api.delete(`/users/${username}/`),
    getGroups : () => api.get('/groups/'),
    createGroup : (name:string) => api.post('/groups/',{name}),
    deleteGroup : (name:string) => api.delete(`/groups/${name}/`),
}

export const settingsAPI = {
    getIntegritySettings : () => api.get('/settings/integrity/'),
    updateIntegritySettings : (enabled:boolean,intervalMinutes:number) =>
        api.put('/settings/integrity/',{enabled:enabled,interval_minutes:intervalMinutes}),
    getIntegrityAudits : (limit:number=50) => api.get(`/audit/?action=SOURCE_HASH_VERIFY&limit=${limit}`),
    // Admin: inspect / update the Hayabusa rules directory
    getHayabusaRules : () => api.get('/settings/hayabusa/rules/'),
    // Admin: inspect / update the CAPA installation (binary + rules)
    getCapaStatus : () => api.get('/settings/capa/rules/'),
    installCapaZip : (file: File) => {
        const form = new FormData();
        form.append('capa_zip', file);
        return api.post('/settings/capa/rules/', form, {
            headers: { 'Content-Type': 'multipart/form-data' },
            timeout: 300000, // a release zip is large; give the copy time
        });
    },
    updateHayabusaRules : () => api.post('/settings/hayabusa/rules/'),
    // Admin: install a Hayabusa release .zip (replaces external/hayabusa)
    uploadHayabusaZip : (file: File) => {
        const body = new FormData();
        body.append('hayabusa_zip', file);
        return api.post('/settings/hayabusa/rules/', body,
            { headers: { 'Content-Type': 'multipart/form-data' } });
    },
}

export interface HayabusaRulesStatus {
    exists: boolean;
    rule_count: number;
    file_count: number;
    rule_files: string[];
    git_head: string;
    version: string;
    rules_dir: string;
}

// CAPA (Mandiant) installation status — see backend/capa/engine.status()
export interface CapaStatus {
    binary_exists: boolean;
    rules_exists: boolean;
    rule_count: number;
    version: string | null;
    rules_version: string | null;
}

export interface YaraRule {
    id_yararule: string;
    yararule_name: string;
    yararule_description: string;
    yararule_path?: string;
    yararule_content?: string;
}

export interface IocType {
    id_ioctype: string;
    ioctype_value: string;
    ioctype_description: string;
}

export interface IntegritySettings {
    enabled: boolean;
    interval_minutes: number;
    updated_at: string;
}

export interface UserEntry {
    username: string;
    email: string;
    is_active: boolean;
    is_superuser: boolean;
    last_login: string | null;
    role: string;
    organisation: string;
    groups: string[];
}

export interface AuditEntry {
    timestamp: string;
    user: string;
    ip: string | null;
    action: string;
    target: string;
    detail: Record<string, unknown> | null;
}

export interface GroupEntry {
    name: string;
    members: string[];
}