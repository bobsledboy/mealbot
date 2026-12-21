import logging

from mealbot.bot import MealBot
from mealbot.config import Settings


def main() -> None:
    settings = Settings()  # type: ignore[call-arg]
    logging.basicConfig(level=settings.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    MealBot(settings).run(settings.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
