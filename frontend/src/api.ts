import type { components } from './contract'

type Models = components['schemas']
export type Session = Models['Session']
export type Run = Models['Detail']
export type Summary = Models['Summary']
export type Change = Models['Change']
export type Submission = Models['Submission']
export type Project = Models['Project']

const errors: Record<string, string> = {
  proposal_mismatch: 'Provide one change per project file, with matching names.',
  invalid_candidate: 'Every proposal must change its file and contain 1 to 8,192 characters.',
  missing_input: 'Provide a goal and at least one rule.',
  version_conflict: 'The source has changed. Reject this run to avoid overwriting the newer version.',
  file_busy: 'Another task is editing this file. Try again shortly.',
  permission_denied: 'You do not have permission for this action.',
  already_decided: 'This run is complete. Refresh the page.',
  model_disabled: 'Model execution is disabled on the server.',
}

export function csrf() {
  return (
    document.cookie
      .split('; ')
      .find((value) => value.startsWith('csrftoken='))
      ?.slice(10) ?? ''
  )
}

async function request<Result>(path: string, payload?: unknown): Promise<Result> {
  const response = await fetch(
    `/api/${path}`,
    payload === undefined
      ? {}
      : {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
          body: JSON.stringify(payload),
        },
  )
  if (response.status === 401) window.location.assign('/login/')
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(
      errors[body.detail] ??
        (response.status === 422
          ? 'Check the project file format.'
          : `Request failed (${response.status})`),
    )
  }
  return response.json()
}

export const api = {
  session: () => request<Session>('session'),
  detail: (id: string) => request<Run>(`runs/${id}`),
  review: (data: Submission) => request<Summary>('runs/review', data),
  sample: () => request<Summary>('runs/sample', {}),
  submit: (data: Models['Request']) => request<Summary>('runs', data),
  decide: (id: string, data: Models['Decision']) => request<Summary>(`runs/${id}/decision`, data),
}
