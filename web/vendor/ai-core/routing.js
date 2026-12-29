/**
 * Choosing a model by the kind of question. Optional: off until the user turns it on.
 *
 * Rules that never bend: a model picked by hand wins; a request never moves to a network farther from
 * the user's computer than the one they chose, unless they allowed that connection.
 */
import { routing as DATA } from './contract.js'

import { farther } from './network.js'

import { windowOf,                } from './types.js'

export const CATEGORIES = Object.keys(DATA.categories)
const RULES = DATA.rules.map(([category, pattern, ...flags]) => ({ category: category            , pattern: new RegExp(pattern, (flags            ).includes('case') ? '' : 'i') }))
const SAMPLE = 4000 // characters looked at

/** The category of a question and how it was found: hint (the application knows), rule or default. */
export function classify(text        , { documents = false, hint }                                         = {})                                                           {
  if (hint && (CATEGORIES            ).includes(hint)) return { category: hint            , how: 'hint' }
  if (documents) return { category: 'documents', how: 'rule' }
  const sample = text.slice(0, SAMPLE)
  const found = RULES.find(r => r.pattern.test(sample))
  return found ? { category: found.category, how: 'rule' } : { category: 'quick', how: 'default' }
}

const mayGo = (current            , target            , allowed                   )          =>
  target.id === current.id || !farther(target.network, current.network) || allowed.includes(target.id)

/** False only when the server says the model cannot do it. Unknown is not a refusal. */
export function capable(info                       , { images, tools, tokens }       )          {
  const window = windowOf(info)
  return !((images && info?.images === false) || (tools && info?.tools === false) || (tokens && window && tokens > window))
}

export function route(
  text        ,
  current            ,
  connections                       ,
  routes        ,
  options                                                                                                                                        = {},
)           {
  const { category } = classify(text, options)
  const stay = (reason                    , wanted         )           => ({ connection: current, model: current.model, category, reason, ...(wanted ? { wanted } : {}) })
  if (options.manual) return stay('manual')
  if (!routes.enabled) return stay('off')
  const entry = routes.table[category]
  const target = connections.find(c => c.id === (entry?.connection ?? current.id))
  const model = entry?.model || target?.model
  if (!entry || !target || !model) return stay('no-route')
  if (!mayGo(current, target, routes.allowed ?? [])) return stay('needs-consent', target.id)
  if (!capable(options.info?.(target.id, model), options)) return stay('not-capable', target.id)
  return { connection: target, model, category, reason: 'routed' }
}

const FALLBACK                       = ['unreachable', 'timeout', 'server', 'rate-limited', 'model-not-found', 'no-model-loaded', 'out-of-memory', 'no-credits']

/** Whether a failed request may go to the backup model instead. */
export const fallbackAllowed = (current            , backup                        , code           , allowed                    = [])          =>
  !!backup && FALLBACK.includes(code) && backup !== current && mayGo(current, backup, allowed)
