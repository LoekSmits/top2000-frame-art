import asyncio
import logging
from pathlib import Path
from samsungtvws.async_art import SamsungTVAsyncArt

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)
_owned = {}


async def _close(tv):
    if tv is not None:
        try:
            await asyncio.wait_for(tv.close(), timeout=5)
        except Exception:
            log.warning('TV connection could not be closed cleanly')


async def check_artmode_async(tv_ip):
    tv = None
    try:
        tv = SamsungTVAsyncArt(host=tv_ip, port=8002)
        await tv.start_listening()
        state = await tv.get_artmode()
        if isinstance(state, dict):
            state = state.get('value')
        return str(state).lower() == 'on'
    except Exception as exc:
        log.warning('Art mode check failed: %s', exc)
        return False
    finally:
        await _close(tv)


async def _inventory(tv):
    try:
        items = await tv.available()
        if not isinstance(items, list):
            return None
        if any(not isinstance(item, dict) or not item.get('content_id') for item in items):
            return None
        return {item['content_id'] for item in items}
    except Exception as exc:
        log.warning('Inventory unavailable; automatic deletion disabled: %s', exc)
        return None


async def upload_to_samsung_frame_async(tv_ip, image_path, matte='none', matte_color='black'):
    tv = None
    try:
        tv = SamsungTVAsyncArt(host=tv_ip, port=8002)
        await tv.start_listening()
        if not await tv.supported():
            log.warning('Art mode is not supported on this TV')
            return None

        previous = None
        try:
            current = await tv.get_current()
            if isinstance(current, dict):
                previous = current.get('content_id')
        except Exception as exc:
            log.warning('Current artwork unknown: %s', exc)

        before = await _inventory(tv)
        last_own = _owned.pop(tv_ip, None)
        path = Path(image_path)
        matte_option = 'none' if matte == 'none' else f'{matte}_{matte_color}'
        new_id = await tv.upload(path.read_bytes(), file_type=path.suffix.lstrip('.'), matte=matte_option)

        if not isinstance(new_id, str) or not new_id:
            log.warning('No valid uploaded artwork ID returned')
            return None

        await asyncio.sleep(2)
        await tv.select_image(new_id, show=True)
        log.info('Album cover selected: %s', new_id)

        # Remember only a newly created ID whose absence was verified before upload.
        if before is not None and new_id not in before and new_id != previous:
            _owned[tv_ip] = new_id

        # Never delete an unknown image, even after an app restart.
        if (before is not None and previous and previous == last_own
                and previous in before and previous != new_id
                and _owned.get(tv_ip) == new_id):
            try:
                await tv.delete_list([previous])
                log.info('Previous app-generated cover removed: %s', previous)
            except Exception as exc:
                log.warning('Old album cover retained: %s', exc)
        else:
            log.info('Previous artwork preserved')

        return new_id
    except Exception as exc:
        log.error('Artwork upload failed: %s', exc)
        return None
    finally:
        await _close(tv)


def check_artmode(tv_ip):
    try:
        return asyncio.run(asyncio.wait_for(check_artmode_async(tv_ip), timeout=12))
    except asyncio.TimeoutError:
        log.warning("Art mode check timed out")
        return False


def upload_to_samsung_frame(tv_ip, image_path, matte='none', matte_color='black'):
    try:
        return asyncio.run(asyncio.wait_for(
            upload_to_samsung_frame_async(tv_ip, image_path, matte, matte_color), timeout=35))
    except asyncio.TimeoutError:
        # Never assume ownership of an image after an ambiguous timeout.
        _owned.pop(tv_ip, None)
        log.warning("Artwork upload timed out; ownership cleared conservatively")
        return None
