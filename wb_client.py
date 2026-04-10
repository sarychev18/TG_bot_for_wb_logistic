import aiohttp
from typing import Dict, List, Optional
import logging
import json
import os

logger = logging.getLogger(__name__)

# Путь к файлу с названиями товаров
PRODUCT_NAMES_FILE = os.path.join(os.path.dirname(__file__), "product_names.json")

def get_product_names() -> Dict[str, str]:
    """Загрузить названия товаров из JSON файла"""
    try:
        with open(PRODUCT_NAMES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

class WBClient:
    """Клиент для работы с API Wildberries"""

    def __init__(self, api_key: str):
        self.api_key = api_key
        # Новые домены (suppliers-api отключён 30.01.2025)
        self.content_url = "https://content-api.wildberries.ru"
        self.marketplace_url = "https://marketplace-api.wildberries.ru"
        self.statistics_url = "https://statistics-api.wildberries.ru"
        self.analytics_url = "https://seller-analytics-api.wildberries.ru"
        self.headers = {
            "Authorization": api_key,
            "Content-Type": "application/json"
        }

    async def get_warehouses(self) -> List[Dict]:
        """Получить список складов продавца"""
        url = f"{self.marketplace_url}/api/v1/warehouses"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=self.headers) as resp:
                resp.raise_for_status()
                return await resp.json()

    async def get_stocks(self, warehouse_id: Optional[int] = None) -> List[Dict]:
        """
        Получить остатки товаров на складах FBO (на складах WB)
        Используется новый асинхронный метод stocks-report/wb-warehouses

        Args:
            warehouse_id: ID конкретного склада (опционально)

        Returns:
            Список товаров с остатками: [{nmId, sku, stock, warehouseId, warehouseName}]
        """
        return await self._get_fbo_stocks()

    async def _get_fbo_stocks(self) -> List[Dict]:
        """Получить остатки FBO через stocks-report/wb-warehouses"""
        import asyncio
        base_url = f"{self.analytics_url}/api/analytics/v1/stocks-report/wb-warehouses"

        async with aiohttp.ClientSession() as session:
            # Шаг 1: Создание задания на генерацию отчёта
            async with session.post(base_url, headers=self.headers, json={}) as resp:
                if resp.status == 204:
                    return []
                resp.raise_for_status()
                data = await resp.json()

            # Проверяем, вернули ли данные сразу или нужен polling
            items = data.get("data", {}).get("items")
            if items:
                # Данные вернулись сразу (синхронный ответ)
                pass
            else:
                # Асинхронный режим — polling по taskId
                task_id = data.get("data", {}).get("taskId") or data.get("taskId")
                if not task_id:
                    raise Exception(f"Не получен taskId или items. Ответ: {data}")

                max_attempts = 60
                status = None
                for attempt in range(max_attempts):
                    await asyncio.sleep(10)

                    async with session.get(
                        f"{base_url}/{task_id}",
                        headers=self.headers
                    ) as resp:
                        resp.raise_for_status()
                        status_data = await resp.json()

                    status = status_data.get("data", {}).get("status") or status_data.get("status")
                    logger.info(f"Статус отчёта (попытка {attempt+1}): {status}")
                    if status == "done":
                        break
                    elif status == "failed":
                        raise Exception("Генерация отчёта не удалась")
                else:
                    raise Exception(f"Таймаут. Последний статус: {status}")

                # Скачивание готового отчёта
                async with session.get(
                    f"{base_url}/{task_id}/download",
                    headers=self.headers
                ) as resp:
                    if resp.status == 204:
                        return []
                    resp.raise_for_status()
                    download_data = await resp.json()
                    items = download_data.get("data", {}).get("items") or download_data.get("items")

        if not items:
            return []

        all_items = []
        for item in items:
            all_items.append({
                "nmId": item.get("nmId"),
                "chrtId": item.get("chrtId"),
                "stock": item.get("quantity", 0),
                "inWayToClient": item.get("inWayToClient", 0),
                "warehouseId": item.get("warehouseId", 0),
                "warehouseName": item.get("warehouseName", ""),
                "regionName": item.get("regionName", ""),
                "vendorCode": "",
            })

        return all_items

    async def get_cards_by_nmid(self, nm_ids: list) -> Dict[int, str]:
        """Получить названия товаров: кэш из файла + Content API для новых"""
        if not nm_ids:
            return {}
        
        unique_nm_ids = set(nm_ids)
        product_names = get_product_names()
        result = {}
        
        # Берём из кэша
        missing = []
        for nm_id in unique_nm_ids:
            name = product_names.get(str(nm_id), "")
            if name:
                result[nm_id] = name
            else:
                missing.append(nm_id)
        
        if not missing:
            return result
        
        # Запрашиваем Content API только для недостающих
        logger.info(f"Запрос Content API для {len(missing)} новых товаров")
        url = f"{self.content_url}/content/v2/get/cards/list"
        found_names = {}
        
        async with aiohttp.ClientSession() as session:
            cursor = None
            found_count = 0
            target = len(missing)
            missing_set = set(missing)
            
            while found_count < target:
                body = {
                    "settings": {
                        "sort": {"ascending": False},
                        "filter": {"withPhoto": -1},
                        "cursor": {"limit": 100}
                    }
                }
                if cursor:
                    body["settings"]["cursor"]["updatedAt"] = cursor["updatedAt"]
                    body["settings"]["cursor"]["nmID"] = cursor["nmID"]
                
                try:
                    async with session.post(url, headers=self.headers, json=body) as resp:
                        if resp.status != 200:
                            break
                        data = await resp.json()
                        cards = data.get("cards", [])
                        if not cards:
                            break
                        
                        for card in cards:
                            card_nm = card.get("nmID")
                            if card_nm in missing_set and card_nm not in found_names:
                                title = card.get("title", "")
                                brand = card.get("brand", "")
                                vendor_code = card.get("vendorCode", "")
                                name = f"{brand} {title}".strip() if brand and title else title or brand or str(card_nm)
                                found_names[card_nm] = {"name": name, "vendorCode": vendor_code}
                                found_count += 1
                        
                        cursor_data = data.get("cursor", {})
                        if cursor_data.get("total", 0) == 0:
                            break
                        cursor = {"updatedAt": cursor_data.get("updatedAt", ""), "nmID": cursor_data.get("nmID", 0)}
                        if len(cards) < 100:
                            break
                except Exception as e:
                    logger.error(f"Ошибка Content API: {e}")
                    break
        
        # Добавляем найденные и сохраняем в файл
        for nm_id, info in found_names.items():
            product_names[str(nm_id)] = info
            result[nm_id] = info
        
        # Для ненайденных — nmId как fallback
        for nm_id in missing:
            if nm_id not in result:
                result[nm_id] = {"name": str(nm_id), "vendorCode": ""}
        
        # Сохраняем обновлённый кэш
        try:
            with open(PRODUCT_NAMES_FILE, "w", encoding="utf-8") as f:
                json.dump(product_names, f, ensure_ascii=False, indent=2)
            logger.info(f"Кэш сохранён: {len(product_names)} товаров")
        except Exception as e:
            logger.error(f"Ошибка сохранения кэша: {e}")
        
        return result

    async def get_stocks_with_names(self) -> List[Dict]:
        """Получить остатки с названиями и артикулами товаров"""
        stocks = await self.get_stocks()
        
        # Собираем все nmId
        nm_ids = list(set(item["nmId"] for item in stocks if item.get("nmId")))
        
        # Получаем названия и артикулы
        cards_info = await self.get_cards_by_nmid(nm_ids)
        
        # Добавляем названия и артикулы к остаткам
        for item in stocks:
            info = cards_info.get(item["nmId"], {"name": str(item["nmId"]), "vendorCode": ""})
            item["name"] = info.get("name", str(item["nmId"]))
            item["vendorCode"] = info.get("vendorCode", "")
        
        return stocks

    async def check_connection(self) -> bool:
        """Проверить подключение к WB API"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.marketplace_url}/api/v1/warehouses",
                    headers=self.headers,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as resp:
                    return resp.status in (200, 401)
        except Exception as e:
            logger.error(f"Ошибка подключения к WB: {e}")
            return False