import 'reflect-metadata';
import { Body, Controller, Get, Post, Param, Module, HttpException, Headers, Res, Req } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import type { NestExpressApplication } from '@nestjs/platform-express';

async function agent(path: string, body?: unknown) {
  let response: Response;
  try {
    response = await fetch(`${process.env.AGENT_URL || `http://127.0.0.1:${process.env.AGENT_PORT || 8000}`}${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Automation-Token': process.env.AUTOMATION_TOKEN || '' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    });
  } catch { throw new HttpException('Python agent service is unavailable', 503); }
  const result = await response.json();
  if (!response.ok) throw new HttpException(result, response.status);
  return result;
}
@Controller('api')
class StudioController {
  @Get('editor') editorList(){return agent('/editor');}
  @Post('editor') editorCreate(@Body() body:unknown){return agent('/editor',body);}
  @Post('editor/backend') editorBackend(@Body() body:unknown){return agent('/editor/backend',body);}
  @Post('editor/setup') editorSetup(){return agent('/editor/setup',{});}
  @Get('editor/:id') editorRead(@Param('id') id:string){return agent(`/editor/${encodeURIComponent(id)}`);}
  @Post('editor/:id/:action') editorAction(@Param('id') id:string,@Param('action') action:string,@Body() body:unknown){return agent(`/editor/${encodeURIComponent(id)}/${encodeURIComponent(action)}`,body);}
  @Get('editor/:id/files/:file') async editorFile(@Param('id') id:string,@Param('file') file:string,@Headers('range') range:string|undefined,@Res() res:any){
    if(!/^[a-f0-9]{32}$/.test(id)||!/^[a-f0-9]{32}\.(mp4|mov|webm|jpg|jpeg|png|mp3|wav|m4a|ogg|zip)$/.test(file))throw new HttpException('Not found',404);
    const upstream=await fetch(`${process.env.AGENT_URL||`http://127.0.0.1:${process.env.AGENT_PORT||8000}`}/editor/${id}/files/${file}`,{headers:{'X-Automation-Token':process.env.AUTOMATION_TOKEN||'',...(range?{Range:range}:{})}});
    res.status(upstream.status);for(const key of ['content-type','content-length','content-range','accept-ranges']){const v=upstream.headers.get(key);if(v)res.setHeader(key,v);}
    if(!upstream.body){res.end();return;}const reader=upstream.body.getReader();res.on('close',()=>reader.cancel().catch(()=>{}));
    try{while(!res.destroyed){const {done,value}=await reader.read();if(done)break;if(!res.write(Buffer.from(value)))await new Promise<void>(resolve=>{res.once('drain',resolve);res.once('close',resolve)});}}finally{res.end();}
  }
  @Get('events') async events(@Req() req:any,@Res() res:any) {
    const abort=new AbortController();res.on('close',()=>abort.abort());
    try {
      const upstream=await fetch(`${process.env.AGENT_URL || `http://127.0.0.1:${process.env.AGENT_PORT || 8000}`}/events`,{headers:{'X-Automation-Token':process.env.AUTOMATION_TOKEN||'','Last-Event-ID':String(req.headers['last-event-id']||'0')},signal:abort.signal});
      if(!upstream.ok||!upstream.body){res.status(503).end();return;}
      res.setHeader('Content-Type','text/event-stream');res.setHeader('Cache-Control','no-cache, no-transform');res.setHeader('X-Accel-Buffering','no');res.flushHeaders();
      const reader=upstream.body.getReader();
      while(!abort.signal.aborted){const {done,value}=await reader.read();if(done)break;if(!res.write(Buffer.from(value)))await new Promise<void>(resolve=>{res.once('drain',resolve);res.once('close',resolve)});}
    } catch {if(!res.headersSent)res.status(503);} finally {res.end();}
  }
  @Get('billing') billing(){return agent('/billing');}
  @Post('billing/settings') budget(@Body() body:unknown){return agent('/billing/settings',body);}
  @Post('estimate') estimate(@Body() body:unknown){return agent('/estimate',body);}
  @Get('videos/:id/history') history(@Param('id') id:string){if(!/^[a-f0-9]{32}$/.test(id))throw new HttpException('Not found',404);return agent(`/videos/${id}/history`);}

  @Get('media/:id/:file') async media(@Param('id') id: string, @Param('file') file: string, @Headers('range') range: string | undefined, @Res() res: any) {
    if (!/^[a-f0-9]{32}$/.test(id) || !/^(final\.mp4|captions\.srt|images\.zip|(production-plan|render-report|asset-manifest)\.json|scene-[1-6]\.(jpg|png|mp4)|voice-[1-6]\.mp3)$/.test(file)) throw new HttpException('Media not found',404);
    try {
      const response = await fetch(`${process.env.AGENT_URL || `http://127.0.0.1:${process.env.AGENT_PORT || 8000}`}/media/${id}/${file}`, {headers:{'X-Automation-Token':process.env.AUTOMATION_TOKEN || '', ...(range?{Range:range}:{})}, signal:AbortSignal.timeout(60000)});
      res.status(response.status);
      for (const name of ['content-type','content-length','content-range','accept-ranges']) {const value=response.headers.get(name);if(value)res.setHeader(name,value);}
      res.end(Buffer.from(await response.arrayBuffer()));
    } catch { throw new HttpException('Media service unavailable',503); }
  }
  @Get('health') health() { return agent('/health'); }
  @Get('studio') studio() { return agent('/studio'); }
  @Post('videos') create(@Body() body: unknown) { return agent('/videos', body); }
  @Post('videos/:id/:action') action(@Param('id') id: string, @Param('action') action: string, @Body() body: unknown) {
    if (action === 'receipt') throw new HttpException('Use the authenticated automation endpoint',403);
    return agent(`/videos/${encodeURIComponent(id)}/${encodeURIComponent(action)}`, body || {});
  }
  @Post('training/export') export() { return agent('/training/export', {}); }
}
@Module({controllers:[StudioController]})
class AppModule {}
async function bootstrap() {
  const app = await NestFactory.create<NestExpressApplication>(AppModule, { bodyParser: true });
  app.useBodyParser('json',{limit:'400kb'});
  await app.listen(Number(process.env.API_PORT || 4000), '127.0.0.1');
}
bootstrap();
