import asyncio
import redis.asyncio as aioredis

async def subscribe_to_admin_telemetry():
    client = await aioredis.from_url("redis://localhost:6379/0", decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe("kenjoe:telemetry:admin")
    
    print("Listening for real-time telemetry broadcasts...")
    async for message in pubsub.listen():
        if message["type"] == "message":
            data = message["data"]
            # Forward data string to connected admin WebSockets
            print("Received Admin Telemetry Update:", data)

if __name__ == "__main__":
    asyncio.run(subscribe_to_admin_telemetry())