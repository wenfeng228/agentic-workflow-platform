import type { components } from './contract'

type Models = components['schemas']
export type Session = Models['Session']
export type Run = Models['Detail']
export type Summary = Models['Summary']
export type Change = Models['Change']
export type Project = Models['Project']

const errors: Record<string, string> = {
  version_conflict: '源文件已更新，不能覆盖新版本。请拒绝本次变更。',
  file_busy: '另一个任务正在处理同一文件，请稍后重试。',
  permission_denied: '当前成员没有操作权限。',
  already_decided: '这次运行已结束，请刷新页面。',
  model_disabled: '服务端未启用模型。',
}

export function csrf() {
  return document.cookie.split('; ').find(value => value.startsWith('csrftoken='))?.slice(10) ?? ''
}

async function request<Result>(path: string, payload?: unknown): Promise<Result> {
  const response = await fetch(`/api/${path}`, payload === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
    body: JSON.stringify(payload),
  })
  if (response.status === 401) window.location.assign('/login/')
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(errors[body.detail] ?? (response.status === 422 ? '请检查项目文件格式。' : `请求失败 (${response.status})`))
  }
  return response.json()
}

export const api = {
  session: () => request<Session>('session'),
  detail: (id: string) => request<Run>(`runs/${id}`),
  sample: () => request<Summary>('runs/sample', {}),
  submit: (data: Models['Request']) => request<Summary>('runs', data),
  decide: (id: string, data: Models['Decision']) => request<Summary>(`runs/${id}/decision`, data),
}
