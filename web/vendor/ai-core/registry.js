/** The providers of the contract, connections to them, and settings without secrets. */
import { providers as DATA } from './contract.js'
import { AiError } from './errors.js'
import { networkOfUrl,              } from './network.js'

export const PROVIDERS                             = DATA.providers
export const VERSION = DATA.contract
export const KINDS = Object.keys(PROVIDERS)

/** Names the applications used before map to the contract's: "custom" is an OpenAI-compatible server. */
export function canonicalKind(kind        )       {
  const name = (DATA.aliases                          )[kind] ?? kind
  if (!Object.hasOwn(PROVIDERS, name)) throw new AiError('bad-address', `unknown provider: ${kind}`)
  return name
}

export function connection(s                    )             {
  const kind = canonicalKind(s.kind)
  const spec = PROVIDERS[kind]
  const base_url = apiBase(kind, s.base_url || spec.base)
  const network = networkOfUrl(base_url)
  return {
    kind, spec, base_url, network,
    model: s.model ?? '',
    id: s.id || kind,
    name: s.name || spec.name,
    params: s.params ?? {},
    connect_seconds: s.connect_seconds ?? 10,
    first_token_seconds: s.first_token_seconds ?? (network === 'internet' ? 120 : 300),
    idle_seconds: s.idle_seconds ?? 120,
    window: s.window,
    paid: spec.paid && network === 'internet',
  }
}

/**
 * The address the API lives at. An address typed without a path gets the provider's usual one; a
 * path that was typed is kept, so addresses saved by the applications go on working.
 */
export function apiBase(kind      , raw        )         {
  let url
  try {
    url = new URL(raw.trim())
  } catch {
    throw new AiError('bad-address', 'not a valid address')
  }
  if ((url.protocol !== 'http:' && url.protocol !== 'https:') || !url.hostname) throw new AiError('bad-address', 'the address must start with http:// or https://')
  if (url.username || url.password) throw new AiError('bad-address', 'put the key in the key field, not in the address')
  if (url.protocol === 'http:' && networkOfUrl(url.href) === 'internet') throw new AiError('bad-address', 'servers on the internet need https://')
  const { dialect, root } = PROVIDERS[kind]
  let path = url.pathname.replace(/\/+$/, '')
  if (dialect === 'gemini') path = path.replace(/\/openai$/, '').replace(/\/v1beta$/, '')
  else if (dialect === 'anthropic') path = path.replace(/\/v1$/, '')
  else if (!path) path = root
  return url.origin + path
}

const EXPORTED = ['id', 'kind', 'name', 'base_url', 'model', 'connect_seconds', 'first_token_seconds', 'idle_seconds', 'window']
const PARAMS = ['temperature', 'top_p', 'top_k', 'presence_penalty', 'repeat_penalty', 'max_tokens', 'stop', 'seed', 'effort']

const pick = (from        , names                   )                          =>
  Object.fromEntries(names.map(n => [n, (from                           )[n]]         ).filter(([, v]) => v !== undefined && v !== null))

/**
 * Settings to carry to another application or computer. Built from a list of allowed fields, so a
 * key can never be among them; the reader is told which connections need one.
 */
export function exportSettings(connections                       , routing         = {}, limits         = {})                          {
  return {
    format: 'ai-core-settings',
    version: 1,
    connections: connections.map(c => ({ ...pick(c, EXPORTED), params: pick(c.params, PARAMS), needs_key: c.spec.key === 'required' })),
    routing,
    limits,
  }
}

export function importSettings(data         )               {
  const file = data
  if (file?.format !== 'ai-core-settings' || file.version !== 1) throw new AiError('bad-request', 'not an ai-core settings file')
  const list = Array.isArray(file.connections) ? (file.connections                             ) : []
  return list.map(c => connection({ ...pick(c, EXPORTED), params: pick(asRecord(c['params']), PARAMS) }                                 ))
}

const asRecord = (v         )         => (v !== null && typeof v === 'object' ? v : {})
