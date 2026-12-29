/**
 * One way to talk to language models for every application of the ecosystem.
 *
 * The contract (providers, error codes, secret patterns, routing rules) is data in `contract/`,
 * shared with the Python version; both pass the same conformance cases. No dependencies.
 *
 * Do not edit a vendored copy inside an application: change `ai-core/` and run `tools/sync.mjs`.
 */
export * from './context.js'
export { AiError, classifyHttp, classifyText, message,                               } from './errors.js'
export * from './fetch-transport.js'
export * from './gateway.js'
export * from './limits.js'
export * from './network.js'
export * from './privacy.js'
export { StreamReader, buildChat, buildCount, buildModels, parseJsonAnswer, parseModels,                  } from './protocol.js'
export * from './registry.js'
export * from './routing.js'
export * from './types.js'
