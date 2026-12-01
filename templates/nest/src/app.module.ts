import { Module } from '@nestjs/common';
import { TaskService } from './service';

@Module({
  providers: [TaskService],
  exports: [TaskService],
})
export class AppModule {}
