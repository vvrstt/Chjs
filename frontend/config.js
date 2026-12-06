/**
 * Конфигурация фронтенда.
 *
 * После деплоя бэкенда на Render подставьте URL сервиса сюда
 * (без слэша на конце) и закоммитьте файл.
 *
 * Можно также переопределить без пересборки (значение запоминается в localStorage):
 *   https://yourname.github.io/chjs/?api=https://chjs-api.onrender.com
 *
 * Для локальной разработки, когда бэкенд сам раздаёт frontend/:
 *   http://localhost:8000/app/?api=same
 */
window.CHJS_CONFIG = {
  API_BASE_URL: "https://chjs-api.onrender.com"
};
