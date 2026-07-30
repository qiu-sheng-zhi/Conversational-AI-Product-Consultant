import asyncio

from app.main import app, lifespan


async def main() -> None:
    async with lifespan(app):
        print("app lifespan: startup and shutdown ok")


if __name__ == "__main__":
    asyncio.run(main())
