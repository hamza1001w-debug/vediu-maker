"""Generate importable workflows; credentials are selected in the n8n editor."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / 'automation' / 'n8n'
OUT.mkdir(parents=True, exist_ok=True)

def node(name, kind, parameters, x, version=4.2):
    return {'id': name.lower().replace(' ', '-'), 'name': name, 'type': 'n8n-nodes-base.' + kind, 'typeVersion': version, 'position': [x, 300], 'parameters': parameters}

def webhook(path):
    return node('Production trigger' if path == 'roshni-produce' else 'Publish trigger', 'webhook', {'httpMethod': 'POST', 'path': path, 'authentication': 'headerAuth', 'responseMode': 'onReceived', 'options': {}}, 0, 2)

def agent_auth(): return {'authentication': 'genericCredentialType', 'genericAuthType': 'httpHeaderAuth'}
def oauth(): return {'authentication': 'genericCredentialType', 'genericAuthType': 'oAuth2Api'}

def save(name, nodes):
    connections = {a['name']: {'main': [[{'node': b['name'], 'type': 'main', 'index': 0}]]} for a, b in zip(nodes, nodes[1:])}
    (OUT / (name + '.json')).write_text(json.dumps({'name': name.replace('-', ' ').title(), 'nodes': nodes, 'connections': connections, 'active': False, 'settings': {'executionOrder': 'v1'}, 'pinData': {}}, indent=2), encoding='utf-8')

save('roshni-production', [webhook('roshni-produce'), node('Start real production', 'httpRequest', {
    'method': 'POST', 'url': 'http://agent:8000/videos', **agent_auth(), 'sendBody': True, 'specifyBody': 'json',
    'jsonBody': '={{ JSON.stringify({topic: $json.body.topic, duration: $json.body.duration || 30, provider: "XAI", output: $json.body.output || "video", visual_mode: $json.body.visual_mode || "generated_video", language: $json.body.language || "ur", translate: $json.body.translate === true, voice: $json.body.voice !== false, subtitles: $json.body.subtitles !== false, confirm_paid: $json.body.confirm_paid === true}) }}', 'options': {'timeout': 30000}}, 300)])

save('roshni-youtube-publisher', [webhook('roshni-publish'),
    node('Require YouTube only', 'if', {'conditions': {'options': {'caseSensitive': True, 'typeValidation': 'strict', 'version': 2}, 'conditions': [{'id': 'platform-check', 'leftValue': '={{ JSON.stringify($json.body.platforms) }}', 'rightValue': '["YouTube"]', 'operator': {'type': 'string', 'operation': 'equals'}}], 'combinator': 'and'}, 'options': {}}, 220, 2.2),
    node('Create upload session', 'httpRequest', {'method': 'POST', 'url': 'https://www.googleapis.com/upload/youtube/v3/videos', **oauth(), 'sendQuery': True, 'queryParameters': {'parameters': [{'name': 'uploadType', 'value': 'resumable'}, {'name': 'part', 'value': 'snippet,status'}]}, 'sendHeaders': True, 'headerParameters': {'parameters': [{'name': 'X-Upload-Content-Type', 'value': 'video/mp4'}, {'name': 'X-Upload-Content-Length', 'value': '={{ String($("Publish trigger").item.json.body.bytes) }}'}]}, 'sendBody': True, 'specifyBody': 'json', 'jsonBody': '={{ JSON.stringify({snippet:{title: $("Publish trigger").item.json.body.title.slice(0,100), description:"Original fictional Urdu motivational story. AI-generated visuals and narration.", categoryId:"22"},status:{privacyStatus:"private",selfDeclaredMadeForKids:false,containsSyntheticMedia:true}}) }}', 'options': {'response': {'response': {'fullResponse': True, 'responseFormat': 'text'}}}}, 440),
    node('Download approved MP4', 'httpRequest', {'url': '={{ $("Publish trigger").item.json.body.media_url }}', **agent_auth(), 'options': {'response': {'response': {'responseFormat': 'file', 'outputPropertyName': 'data'}}, 'timeout': 180000}}, 660),
    node('Upload MP4 to YouTube', 'httpRequest', {'method': 'PUT', 'url': '={{ $("Create upload session").item.json.headers.location }}', **oauth(), 'sendBody': True, 'contentType': 'binaryData', 'inputDataFieldName': 'data', 'sendHeaders': True, 'headerParameters': {'parameters': [{'name': 'Content-Type', 'value': 'video/mp4'}]}, 'options': {'timeout': 300000}}, 880),
    node('Record platform receipt', 'httpRequest', {'method': 'POST', 'url': '={{ $("Publish trigger").item.json.body.receipt_url }}', **agent_auth(), 'sendBody': True, 'specifyBody': 'json', 'jsonBody': '={{ JSON.stringify({platform:"YouTube",external_id:$json.id}) }}', 'options': {}}, 1100)])
print('Generated two inactive n8n workflows. Configure credentials before activation.')
