// @vitest-environment node

import { afterEach, describe, expect, it, vi } from "vitest"
import OpenAI from "openai"
import { goAnalysis } from "@/lib/mock-data"
import { defaultProfile, detectedJob } from "@/lib/mock-data"
import { createOpenAITransport } from "./openai"

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe("OpenAI analysis transport", () => {
  it.each([true, false])("verifies report grounding using the original profile and task (%s)", async (supported) => {
    let auditInput = ""
    vi.stubGlobal("fetch", vi.fn(async (_input: unknown, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body))
      expect(body).toMatchObject({model:"gpt-6-luna",max_completion_tokens:1000,reasoning_effort:"none",response_format:{type:"json_object"}})
      expect(body).not.toHaveProperty("temperature")
      expect(body).not.toHaveProperty("thinking")
      expect(body).not.toHaveProperty("max_tokens")
      auditInput = body.messages[0].content + body.messages[1].content
      return new Response(JSON.stringify({ choices: [{ message: { content: JSON.stringify({ supported, englishRequirementsComplete: true, englishRequirements: [], unsupportedClaims: supported ? [] : ["Czech proficiency is not required for AI-generated CZ content"] }) } }] }), { status: 200, headers: { "content-type": "application/json" } })
    }))
    const transport = createOpenAITransport({ apiKey: "test-key" })
    expect(transport.verifyGrounding).toBeTypeOf("function")
    const result = await transport.verifyGrounding!({ profile: defaultProfile, job: { ...detectedJob, description: "AI generation of product titles (EN/CZ – CZ required)" }, locale: "en", memory: [] }, goAnalysis)
    expect(result).toMatchObject({ supported, englishRequirementsComplete: true, englishRequirements: [], unsupportedClaims: supported ? [] : ["Czech proficiency is not required for AI-generated CZ content"] })
    expect(auditInput).toContain("AI-generated")
    expect(auditInput).toContain("EN/CZ")
    expect(auditInput).toContain("Backend Developer")
    expect(auditInput).toContain("unsupportedClaims")
  })
  it("sends a JSON chat completion through the direct OpenAI API", async () => {
    let requestedUrl = ""
    let requestedBody: Record<string, unknown> = {}

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        requestedUrl = String(input)
        requestedBody = JSON.parse(String(init?.body))

        return new Response(
          JSON.stringify({
            id: "generation-test",
            object: "chat.completion",
            created: 0,
            model: "test/free-model",
            choices: [
              {
                index: 0,
                finish_reason: "stop",
                message: {
                  role: "assistant",
                  content: JSON.stringify(goAnalysis),
                },
              },
            ],
            output: [
              {
                type: "message",
                role: "assistant",
                content: [
                  {
                    type: "output_text",
                    text: JSON.stringify(goAnalysis),
                  },
                ],
              },
            ],
            usage: {
              prompt_tokens: 1,
              completion_tokens: 1,
              total_tokens: 2,
            },
          }),
          { status: 200, headers: { "content-type": "application/json" } },
        )
      }),
    )

    const transport = createOpenAITransport({
      apiKey: "test-openai-key",
    })
    const result = await transport({} as never, {
      instructions: "System instructions",
      input: "User input",
    })

    expect(requestedUrl).toBe(
      "https://api.openai.com/v1/chat/completions",
    )
    expect(requestedBody).toMatchObject({
      model: "gpt-6-luna",
      max_completion_tokens: 1200,
      messages: [
        {
          role: "system",
          content: expect.stringMatching(
            /System instructions[\s\S]*Return only valid JSON[\s\S]*"score"[\s\S]*"breakdown"/,
          ),
        },
        { role: "user", content: "User input" },
      ],
      response_format: {
        type: "json_object",
      },
      reasoning_effort: "none",
    })
    expect(requestedBody).not.toHaveProperty("temperature")
    expect(requestedBody).not.toHaveProperty("thinking")
    expect(requestedBody).not.toHaveProperty("max_tokens")
    expect(result).toEqual(goAnalysis)
  })

  it("maps an SDK connection timeout to the stable timeout error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new OpenAI.APIConnectionTimeoutError()),
    )
    const transport = createOpenAITransport({
      apiKey: "test-openai-key",
    })

    await expect(
      transport({} as never, {
        instructions: "System instructions",
        input: "User input",
      }),
    ).rejects.toMatchObject({ code: "timeout" })
  })
})

it('test_analysis_audit_and_retry_are_three_calls_one_operation', async () => {
  const { createWebsiteOperation } = await import('@/lib/metrics/operations')
  const { analyzeJob } = await import('./service')
  const sink = { start: vi.fn<(call: import('@/lib/metrics/provider').ProviderAttempt)=>Promise<void>>().mockResolvedValue(undefined), finish: vi.fn<(call: import('@/lib/metrics/provider').ProviderAttempt)=>Promise<void>>().mockResolvedValue(undefined) }
  const context = createWebsiteOperation({visitorId:'11111111-1111-4111-8111-111111111111',environment:'test',name:'analysis',now:Date.now})
  const responses = [ {...goAnalysis,strengths:['invalid-fact']}, {...goAnalysis,strengths:[]}, {supported:true,unsupportedClaims:[],englishRequirementsComplete:true,englishRequirements:[]} ]
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({choices:[{message:{content:JSON.stringify(responses.shift())}}],usage:{prompt_tokens:12,completion_tokens:4}}), {headers:{'content-type':'application/json'}})))
  const transport = createOpenAITransport({apiKey:'test-key',operation:context,attemptSink:sink})
  const result = await analyzeJob({profile:defaultProfile,job:detectedJob,locale:'en',memory:[]},transport)
  expect(result.strengths).toEqual([])
  expect(sink.start).toHaveBeenCalledTimes(3)
  expect(sink.finish).toHaveBeenCalledTimes(3)
  for (const [call] of [...sink.start.mock.calls, ...sink.finish.mock.calls]) {
    expect(call).toMatchObject({provider:"openai",model:"gpt-6-luna",policyVersion:"fitcheck.llm.policy.v2"})
  }
  expect(sink.start.mock.calls.map(([call]) => [call.operationId,call.purpose,call.ordinal])).toEqual([
    [context.operationId,'analysis.generate',1],[context.operationId,'analysis.generate',2],[context.operationId,'analysis.audit',3],
  ])
})

it.each([true, false])("requires structured English proof from the actual OpenAI adapter (%s)", async complete => {
  vi.stubGlobal("fetch", vi.fn(async (_input: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body))
    expect(body.messages[0].content).toContain("englishRequirementsComplete")
    expect(body.messages[0].content).toContain("modalities")
    const schema = JSON.parse(body.messages[0].content.split("Final response schema: ")[1])
    expect(schema.required).toEqual(expect.arrayContaining(["supported", "unsupportedClaims", "englishRequirementsComplete", "englishRequirements"]))
    const data = JSON.parse(body.messages[1].content)
    expect(data.locale).toBe("ru")
    expect(data.report.strengthIds).toContain("english")
    expect(data.report.breakdown).toEqual(goAnalysis.breakdown)
    const proof = complete ? {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: "English B2 speaking", taskSource: "description", languageContext: {source: "description", quote: "English B2 speaking"}}]} : {}
    return new Response(JSON.stringify({choices: [{message: {content: JSON.stringify({supported: true, unsupportedClaims: [], ...proof})}}]}), {status: 200, headers: {"content-type": "application/json"}})
  }))
  const transport = createOpenAITransport({apiKey: "test-key"})
  expect(transport.structuredEnglishAudit).toBe(true)
  const request = {profile: defaultProfile, job: {...detectedJob, description: "English B2 speaking"}, locale: "ru" as const, memory: []}
  const analysis = {...goAnalysis, strengthEvidence: [{id: "english", profileFields: ["englishLevel"], taskFields: ["description"]}]}
  if (complete) await expect(transport.verifyGrounding!(request, analysis)).resolves.toMatchObject({englishRequirementsComplete: true})
  else await expect(transport.verifyGrounding!(request, analysis)).rejects.toMatchObject({code: "invalid_output"})
})

it.each([true, false])("audits English and breakdown without an English strength (%s)", async complete => {
  vi.stubGlobal("fetch", vi.fn(async (_input: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body))
    expect(body.messages[0].content).toContain("englishRequirementsComplete")
    expect(body.messages[0].content).toContain("breakdown")
    const data = JSON.parse(body.messages[1].content)
    expect(data.report.strengthIds).toEqual([])
    expect(data.report.breakdown).toEqual(goAnalysis.breakdown)
    const proof = complete ? {englishRequirementsComplete: true, englishRequirements: [{level: "B2", required: true, taskQuote: "English B2 required", taskSource: "description", languageContext: {source: "description", quote: "English B2 required"}}]} : {}
    return new Response(JSON.stringify({choices: [{message: {content: JSON.stringify({supported: true, unsupportedClaims: [], ...proof})}}]}), {status: 200, headers: {"content-type": "application/json"}})
  }))
  const transport = createOpenAITransport({apiKey: "test-key"})
  const request = {profile: defaultProfile, job: {...detectedJob, description: "English B2 required"}, locale: "en" as const, memory: []}
  const analysis = {...goAnalysis, strengthEvidence: [], strengths: []}
  if (complete) await expect(transport.verifyGrounding!(request, analysis)).resolves.toMatchObject({englishRequirementsComplete: true})
  else await expect(transport.verifyGrounding!(request, analysis)).rejects.toMatchObject({code: "invalid_output"})
})

it("accepts linked source citations through the actual OpenAI adapter", async () => {
  const { analyzeJob } = await import("./service")
  const request = {profile: {...defaultProfile, englishLevel: "Advanced" as const}, job: {...detectedJob, title: "English customer support specialist", description: "Required CEFR level B2 for customer calls."}, locale: "en" as const, memory: []}
  const generated = {...goAnalysis, summary: "English C1 meets the required B2.", strengths: []}
  const audit = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{
    level: "B2", required: true, taskQuote: request.job.description, taskSource: "description",
    languageContext: {source: "title", quote: request.job.title},
  }]}
  let call = 0
  vi.stubGlobal("fetch", vi.fn(async (_input: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body))
    if (call === 1) {
      expect(body.messages[0].content).toContain("languageContext")
      expect(body.messages[0].content).toContain("taskSource")
      expect(JSON.parse(body.messages[1].content).report.strengthIds).toEqual([])
    }
    return new Response(JSON.stringify({choices: [{message: {content: JSON.stringify(call++ === 0 ? generated : audit)}}]}), {status: 200, headers: {"content-type": "application/json"}})
  }))
  const result = await analyzeJob(request, createOpenAITransport({apiKey: "test-key"}))
  expect(result.summary).toBe(generated.summary)
  expect(result.score).toBe(generated.score)
  expect(call).toBe(2)
  expect(JSON.stringify(result)).not.toContain("languageContext")
})

it("rechecks only the conflicting audit through OpenAI and records all three calls", async () => {
  const {analyzeJob} = await import("./service")
  const {createWebsiteOperation} = await import("@/lib/metrics/operations")
  const sink = {start: vi.fn().mockResolvedValue(undefined), finish: vi.fn().mockResolvedValue(undefined)}
  const operation = createWebsiteOperation({visitorId: "11111111-1111-4111-8111-111111111111", environment: "test", name: "analysis", now: Date.now})
  const request = {profile: {...defaultProfile, englishLevel: "Advanced" as const}, job: {...detectedJob, title: "English B2B copywriter", description: "German language skills at A2", skills: ["English B2"]}, locale: "en" as const, memory: []}
  const generated = {...goAnalysis, strengths: ["english"]}
  const bad = {supported: true, unsupportedClaims: [], englishRequirementsComplete: true, englishRequirements: [{level: "A2", required: true, taskQuote: "Invented A2 requirement", taskSource: "description", languageContext: {source: "title", quote: request.job.title}}]}
  const good = {...bad, englishRequirements: [{level: "B2", required: true, taskQuote: "English B2", taskSource: "skills.0", languageContext: {source: "skills.0", quote: "English B2"}}]}
  const replies = [generated, bad, good]
  let call = 0
  vi.stubGlobal("fetch", vi.fn(async (_input: unknown, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body))
    if (call === 2) {
      expect(body.messages).toHaveLength(3)
      expect(body.messages[2].content).toContain("UNTRUSTED AUDIT FEEDBACK")
      expect(body.messages[2].content).toContain("source")
      expect(JSON.parse(body.messages[1].content).report.breakdown).toEqual(generated.breakdown)
    }
    return new Response(JSON.stringify({choices: [{message: {content: JSON.stringify(replies[call++])}}], usage: {prompt_tokens: 12, completion_tokens: 4}}), {status: 200, headers: {"content-type": "application/json"}})
  }))
  const result = await analyzeJob(request, createOpenAITransport({apiKey: "test-key", operation, attemptSink: sink}))
  expect(result.strengthEvidence?.[0].id).toBe("english")
  expect(result.score).toBe(generated.score)
  expect(sink.start.mock.calls.map(([item]) => [item.operationId, item.purpose, item.ordinal])).toEqual([
    [operation.operationId, "analysis.generate", 1], [operation.operationId, "analysis.audit", 2], [operation.operationId, "analysis.audit", 3],
  ])
  expect(sink.finish).toHaveBeenCalledTimes(3)
})
