import 'reflect-metadata';
import { Body, Controller, Get, Post, Param, Module, HttpException, Headers, Res } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import type { ServerResponse } from 'node:http';

const upstream = process.env.AGENT_URL || `http://127.0.0.1:${process.env.AGENT_PORT || 8000}`;
const auth = { 'X-Automation-Token': process.env.AUTOMATION_TOKEN || '' };

async function agent(path: string, body?: unknown) {
  let response: Response;
  try {
    response = await fetch(upstream + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    });
  } catch {
    throw new HttpException('Local generation service is unavailable', 503);
  }
  const result = await response.json();
  if (!response.ok) throw new HttpException(result, response.status);
  return result;
}

@Controller('api')
class LocalController {
  @Get('health') health() { return agent('/health'); }
  @Get('local/jobs') jobs() { return agent('/local/jobs'); }
  @Post('local/jobs') create(@Body() body: unknown) { return agent('/local/jobs', body); }
  @Get('local/models') models() { return agent('/local/models'); }
  @Post('local/models') configure(@Body() body: unknown) { return agent('/local/models', body); }
  @Post('local/setup') setup() { return agent('/local/setup', {}); }

  @Get(['local/files/:id/:file', 'media/:id/:file'])
  async media(@Param('id') id: string, @Param('file') file: string,
              @Headers('range') range: string | undefined, @Res() res: ServerResponse) {
    if (!/^[a-f0-9]{32}$/.test(id) || !/^(?:[a-f0-9]{32}|final)\.mp4$/.test(file)) {
      throw new HttpException('Video file not found', 404);
    }
    const abort = new AbortController();
    res.on('close', () => abort.abort());
    try {
      const path = file === 'final.mp4' ? 'media' : 'local/files';
      const response = await fetch(`${upstream}/${path}/${id}/${file}`, {
        headers: { ...auth, ...(range ? {Range: range} : {}) }, signal: abort.signal,
      });
      res.statusCode = response.status;
      for (const name of ['content-type', 'content-length', 'content-range', 'accept-ranges']) {
        const value = response.headers.get(name);
        if (value) res.setHeader(name, value);
      }
      if (!response.body) return;
      const reader = response.body.getReader();
      while (!abort.signal.aborted) {
        const {done, value} = await reader.read();
        if (done) break;
        if (!res.write(Buffer.from(value))) {
          await new Promise<void>(resolve => {
            const done = () => {
              res.off('drain', done);
              res.off('close', done);
              resolve();
            };
            res.once('drain', done);
            res.once('close', done);
          });
        }
      }
    } catch {
      if (!res.headersSent && !abort.signal.aborted) {
        res.removeHeader('content-length');
        res.statusCode = 503;
      }
    } finally {
      res.end();
    }
  }
}

@Module({ controllers: [LocalController] })
class AppModule {}

async function bootstrap() {
  const app = await NestFactory.create(AppModule);
  await app.listen(Number(process.env.API_PORT || 4000), '127.0.0.1');
}
void bootstrap();
