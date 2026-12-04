import { writeFileSync } from "node:fs";
import policy from "../http-policy.json" with { type: "json" };

const dir = process.argv[2];
const headers = Object.entries(policy.headers).map(
  ([name, value]) => `add_header ${name} ${JSON.stringify(value)} always;`
);
headers.push("add_header Content-Security-Policy $naviboat_csp always;");
writeFileSync(`${dir}/security-headers.inc`, headers.join("\n") + "\n");
writeFileSync(`${dir}/security-policy.conf`, `map $uri $naviboat_csp {
    default                                     ${JSON.stringify(policy.page)};
    ~^/bridge/action-bridge[.]html$               ${JSON.stringify(policy.bridge)};
    ~^/runtime/sandbox-worker[.]js$               ${JSON.stringify(policy.worker)};
}
`);
