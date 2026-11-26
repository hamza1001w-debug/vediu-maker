# Own-model production backend

The app now also provides built-in local inference without a server URL. See [Built-in models](BUILTIN_MODELS.md) for setup, actual model provenance and CPU draft limitations. This document describes the optional advanced external local server.

New production now defaults to **My own backend / local models**. This mode never calls the cloud estimate endpoint, consumes a paid quote, or uses OpenAI/xAI credentials. Paid providers remain a separate explicit selection with their spending protections intact.

After the code update, restart the app once with `npm.cmd run dev`. In New production, enter your existing local server address and click **Save & test connection**. This saves `data/local-backend.json` and takes effect immediately. The app rejects its own dashboard/service ports (3000, 4000 and 8000). A server that is absent or not ready cannot generate a video; changing a label or entering the dashboard address does not install models.

Alternatively, set the URL in `.env` and restart (a saved dashboard connection takes priority):

```dotenv
LOCAL_MODEL_URL=http://127.0.0.1:YOUR_PORT
```

The address must use HTTP loopback. Redirects are rejected. This adapter does not install models or convert a provider model into a locally trained model.

Your server contract:

- `GET /health` returns `{"ready":true,"models":{"script":"your-script-model","video":"your-video-model","voice":"your-voice-model"}}`. Report ready only after required models are loaded.
- `POST /generate` accepts `{"request_id":"unique-id","brief":"story direction","duration":15,"language":"en","voice":true,"subtitles":false,"provider":"local","allow_cloud":false}`.
- Return `{"video_base64":"BASE64_OF_COMPLETE_MP4","script":"optional completed script","models":{}}` after local scriptwriting, visual generation, voice and assembly finish. Maximum returned MP4 is 128 MB. This first adapter is synchronous; generation has a one-hour timeout. Honor request_id for backend deduplication. Failed/uncertain jobs are not automatically resubmitted.

The dashboard validates the returned video by decoding it and saves it as a new Editor export. Original files and earlier exports remain untouched. Local jobs use CPU/GPU/electricity but no application API-credit allocation. If your server uses a different API, adapt its routes to this contract; do not enter an OpenAI/xAI service address.

The earlier ComfyUI workflow connector is still available under Editor → Local model. It is separate from this complete script/video/voice backend contract.
