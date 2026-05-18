import os
import asyncio
import aiohttp
from tqdm import tqdm


# Limit concurrency (VERY important)
MAX_CONCURRENT_DOWNLOADS = 3


async def get_remote_size(session, url):
    try:
        async with session.head(url, allow_redirects=True) as response:
            if response.status >= 400:
                return None

            content_length = response.headers.get("content-length")
            if content_length and content_length.isdigit():
                return int(content_length)

    except Exception:
        return None

    return None


async def download_file(session, url, dest_path, semaphore):
    async with semaphore:
        try:
            existing_size = 0

            if os.path.exists(dest_path):
                existing_size = os.path.getsize(dest_path)

            remote_size = await get_remote_size(session, url)

            if remote_size is not None:
                if existing_size == remote_size:
                    print(f"Already exists: {os.path.basename(dest_path)}")
                    return

                if existing_size > remote_size:
                    print(f"Local file is larger than remote, restarting: {os.path.basename(dest_path)}")
                    existing_size = 0

            headers = {}
            if existing_size > 0:
                headers["Range"] = f"bytes={existing_size}-"

            async with session.get(url, headers=headers) as response:
                if response.status == 416:
                    if remote_size is not None and existing_size == remote_size:
                        print(f"Already exists: {os.path.basename(dest_path)}")
                        return

                    raise Exception("HTTP 416 Range Not Satisfiable")

                if response.status == 200 and existing_size > 0:
                    print(f"\nServer doesn't support resume, restarting: {os.path.basename(dest_path)}")
                    existing_size = 0

                if response.status not in (200, 206):
                    raise Exception(f"HTTP {response.status}")

                content_length = int(response.headers.get("content-length", 0))
                total_size = content_length + existing_size

                mode = "ab" if existing_size > 0 else "wb"

                with open(dest_path, mode) as f, tqdm(
                    total=total_size,
                    initial=existing_size,
                    unit="B",
                    unit_scale=True,
                    desc=os.path.basename(dest_path),
                    leave=True,
                ) as pbar:
                    async for chunk in response.content.iter_chunked(1024 * 32):
                        f.write(chunk)
                        pbar.update(len(chunk))

        except Exception as e:
            print(f"\nFailed: {url} -> {e}")



async def run_downloads(download_jobs):
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)

    async with aiohttp.ClientSession() as session:
        tasks = [
            download_file(session, url, path, semaphore)
            for url, path in download_jobs
        ]

        await asyncio.gather(*tasks)


def main():
    import requests

    API_URL = "http://new.circleftp.net:5000/api/posts/" + input(
        "Please enter the show ID\n"
    )

    response = requests.get(API_URL)
    data = response.json()

    title = data["title"].replace(" ", "_")
    os.makedirs(title, exist_ok=True)

    # Show seasons
    print("\nAvailable Seasons:\n")
    for idx, season in enumerate(data["content"], start=1):
        print(f"{idx}. {season['seasonName']} ({len(season['episodes'])} episodes)")

    choice = input(
        "\nEnter season numbers (e.g. 1 or 1,2) or 'all':\n"
    ).strip().lower()

    if choice == "all":
        selected_seasons = data["content"]
    else:
        indices = [int(x.strip()) - 1 for x in choice.split(",")]
        selected_seasons = [data["content"][i] for i in indices]

    # Build job list
    download_jobs = []

    for season in selected_seasons:
        season_name = season["seasonName"].replace(" ", "_")
        season_folder = os.path.join(title, season_name)
        os.makedirs(season_folder, exist_ok=True)

        for episode in season["episodes"]:
            link = episode["link"]
            file_name = os.path.basename(link)
            dest_path = os.path.join(season_folder, file_name)

            download_jobs.append((link, dest_path))

    # Run async downloads
    asyncio.run(run_downloads(download_jobs))


if __name__ == "__main__":
    main()