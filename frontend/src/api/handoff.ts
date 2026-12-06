import { request } from './client'

export type HandoffResult<T = unknown> = {
  ok: boolean
  message: string
  data: T | null
}

export type Segment = { cert_no: string; version: string }

export type ChainInput = {
  chain_key?: string
  root: Segment
  intermediate: Segment
  end: Segment
}

export type PackageImportInput = {
  package_no: string
  filename?: string
  fingerprint?: string
  adopted_version?: string
  chains: ChainInput[]
}

export type SupplementInput = {
  package_no: string
  target_package_no: string
  approved: boolean
  chains: ChainInput[]
}

async function post<T>(path: string, body: unknown): Promise<HandoffResult<T>> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as HandoffResult<T>
}

async function get<T>(path: string): Promise<HandoffResult<T>> {
  const response = await request(path)
  if (!response.ok) throw new Error('交接包数据读取失败')
  return (await response.json()) as HandoffResult<T>
}

export const importPackage = (input: PackageImportInput) =>
  post('/api/handoff/import', input)

export const supplementPackage = (input: SupplementInput) =>
  post('/api/handoff/supplement', input)

export const confirmChain = (chain_key: string) =>
  post('/api/handoff/chains/confirm', { chain_key })

export const confirmDownstream = (chain_key: string) =>
  post('/api/handoff/chains/downstream', { chain_key })

export const interruptChain = (chain_key: string) =>
  post('/api/handoff/chains/interrupt', { chain_key })

export const resumeChain = (package_no: string, chain_key: string) =>
  post('/api/handoff/chains/resume', { package_no, chain_key })

export const fetchSupplements = () =>
  get<unknown[]>('/api/handoff/supplements')

export const traceChain = (chain_key: string) =>
  get<unknown>(`/api/handoff/chains/${encodeURIComponent(chain_key)}/trace`)
