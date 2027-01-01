# Adding Infomaniak as a second provider

**Status:** draft. This configuration has not been run in this setup.

Infomaniak offers open-weights models through an OpenAI-compatible API. Adding it opens a second address in the sandbox, so repeat all checks in step 3 of the [README](../README.md#step-3-check-the-sandbox) afterwards.

## Models

| Name in opencode | Note |
|---|---|
| `infomaniak/zai-org/GLM-5.3-Flash` | First choice; Infomaniak's pick for code and agents |
| `infomaniak/moonshotai/Kimi-K2.6` | Fallback |

Both were marked as beta on 1 January 2027, so they may change or disappear. Check the current prices in the Infomaniak Manager.

## 1. Create the token

Create an AI Services product and an API token limited to `ai-tools`. A credit card is required, so **set the spending limit first**. The product ID is shown on the AI Tools page in the Manager.

Add both to `~/.config/agent-lab/secrets.env` on the host:

```ini
INFOMANIAK_API_TOKEN=...
INFOMANIAK_PRODUCT_ID=...
```

## 2. Allow the address in the proxy

`proxy/Caddyfile`, before the last `handle` block:

```text
	@infomaniak {
		method POST
		path /infomaniak/v1/chat/completions
	}
	handle @infomaniak {
		route {
			request_body {
				max_size 32MB
			}
			log_append <request_body {http.request.body}
			log_append response_body {http.response.body}

			rewrite * /2/ai/{env.INFOMANIAK_PRODUCT_ID}/openai/v1/chat/completions
			reverse_proxy https://api.infomaniak.com {
				header_up Host {upstream_hostport}
				header_up Authorization "Bearer {env.INFOMANIAK_API_TOKEN}"
				header_up Accept-Encoding identity
			}
		}
	}
```

## 3. Give the agent a placeholder

`compose.yaml`, in the `environment` of the agent:

```yaml
      INFOMANIAK_API_TOKEN: placeholder
```

## 4. Add the provider to opencode

`agent/opencode.jsonc`, in `providers`:

```jsonc
    "infomaniak": {
      "name": "Infomaniak",
      "env": ["INFOMANIAK_API_TOKEN"],
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://proxy:8080/infomaniak/v1" },
      "models": {
        "zai-org/GLM-5.3-Flash": {
          "name": "GLM 5.3 Flash",
          "limit": { "context": 400000, "output": 32000 }
        },
        "moonshotai/Kimi-K2.6": {
          "name": "Kimi K2.6",
          "limit": { "context": 256000, "output": 32000 }
        }
      }
    }
```

In `policies`, after the line for `anthropic`:

```jsonc
    { "action": "provider.use", "resource": "infomaniak", "effect": "allow" }
```

## 5. Check and run

1. In the README, update the sandbox section and check C, which expects the proxy to refuse the Infomaniak address. Use another path there, such as `/other/v1/chat/completions`.
2. In `report.py`, allow the new path in `ALLOWED` too. Otherwise the report shows these requests as refused. The report doesn't know Infomaniak's answer format yet, so it shows these answers as raw text.
3. Recreate the proxy on the host: `docker compose up -d --force-recreate proxy`
4. Repeat all sandbox checks.
5. Run the example task:

   ```sh
   python3 harness.py sum-by-category infomaniak/zai-org/GLM-5.3-Flash
   ```

`cost_reported` may be zero or wrong for Infomaniak. Work out the cost from the token columns and the current prices.

## Sources

- [Models](https://www.infomaniak.com/en/hosting/ai-services/open-source-models)
- [opencode guide](https://www.infomaniak.com/en/support/faq/2948)
- [Billing and limits](https://www.infomaniak.com/en/support/faq/2845)
