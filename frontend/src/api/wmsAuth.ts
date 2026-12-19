import client from './client'

export * from './wmsAuthStorage'

export const wmsAuthApi = {
  login: (username: string, password: string) =>
    client.post('/api/wms/auth/login', { username, password }),
  logout: () => client.post('/api/wms/auth/logout'),
  me: () => client.get('/api/wms/auth/me'),
  changePassword: (oldPassword: string, newPassword: string) =>
    client.put('/api/wms/auth/me/password', { old_password: oldPassword, new_password: newPassword }),
  listUsers: () => client.get('/api/wms/auth/users'),
  listApprovers: () => client.get('/api/wms/auth/approvers'),
  createUser: (data: { username: string; password: string; display_name: string; is_admin?: boolean }) =>
    client.post('/api/wms/auth/users', data),
  updateUser: (id: number, data: Record<string, unknown>) =>
    client.put(`/api/wms/auth/users/${id}`, data),
}

export const wmsApprovalChainApi = {
  list: () => client.get('/api/wms/approval-chain/'),
  update: (steps: { label: string; approver_user_id: number }[]) =>
    client.put('/api/wms/approval-chain/', { steps }),
}
