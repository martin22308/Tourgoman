import { getLlama, LlamaChatSession } from "node-llama-cpp";
import fs from "node:fs";
const { system, prompt } = JSON.parse(fs.readFileSync(0, "utf8"));
const llama = await getLlama({ gpu: false, build: "never" });
const model = await llama.loadModel({ modelPath: process.env.LOCAL_MODEL });
const context = await model.createContext({
  contextSize: 4096,
  threads: 2,
  batchSize: 128,
  ignoreMemorySafetyChecks: true,
});
const session = new LlamaChatSession({
  contextSequence: context.getSequence(),
  systemPrompt: system,
});
const grammar = await llama.createGrammar({
  grammar: String.raw`root ::= [\u0600-\u06ff0-9 «».,!():%\n–-]+`,
});
const out = await session.prompt(prompt, {
  grammar,
  temperature: 0,
  maxTokens: 900,
});
console.log(
  "RESULT:" +
    JSON.stringify(out.replace(/<think>[\s\S]*?<\/think>/g, "").trim()),
);
await llama.dispose();
