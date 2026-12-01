import { Module } from '@nestjs/common';
import { TaskService } from './service';
import { ClockPort } from './ports';
import { SystemClock } from './adapters';
import { JsonLoggerService } from './log.service';

@Module({
  providers: [
    TaskService,
    JsonLoggerService,
    // Ports are bound to adapters here, at the edge -- never inside the service.
    { provide: ClockPort, useClass: SystemClock },
  ],
  exports: [TaskService],
})
export class AppModule {}
