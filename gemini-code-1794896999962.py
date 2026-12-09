from redis_publisher import RedisTelemetryPublisher

class TelemetryBackgroundWorker:
    def __init__(self, ring_buffer, scorer, ml_classifier, redis_publisher: RedisTelemetryPublisher, batch_interval_s: float = 2.0):
        self.ring_buffer = ring_buffer
        self.scorer = scorer
        self.ml_classifier = ml_classifier
        self.redis_publisher = redis_publisher
        self.batch_interval_s = batch_interval_s
        self._is_running = False

    async def _worker_loop(self):
        while self._is_running:
            start_time = asyncio.get_event_loop().time()
            batch = []

            # Drain ring buffer
            while len(batch) < 100:
                chunk = self.ring_buffer.pop()
                if chunk is None:
                    break
                batch.append(chunk)

            if batch:
                # 1. Run Heuristic Evaluation
                score_result = self._process_batch(batch)
                
                # 2. Run ML Random Forest Classification
                ikl_vals = [c.metric_value_a for c in batch if c.event_type == 1]
                fix_vals = [c.metric_value_a for c in batch if c.event_type == 2]
                error_density = sum(1 for c in batch if c.event_type == 1 and c.metric_value_b > 0) / len(batch)
                resp_lat = next((c.metric_value_a for c in batch if c.event_type == 3), 2.0)
                
                ml_result = self.ml_classifier.predict_state(ikl_vals, error_density, fix_vals, resp_lat)

                # 3. Broadcast live via Redis Pub/Sub to Admin Dashboard
                await self.redis_publisher.publish_telemetry(
                    client_id="kenjoe_client_node_01",
                    score_result=score_result,
                    ml_prediction=ml_result
                )

            elapsed = asyncio.get_event_loop().time() - start_time
            await asyncio.sleep(max(0.1, self.batch_interval_s - elapsed))