# volumechanger

MQTT-керований агент гучності для старого MacBook, що працює музичним плеєром.
Керування з телефона йде через Home Assistant, HA і Mac спілкуються через
MQTT-брокер (`mosquitto` на `nc.u-ai.cloud:8883`, TLS).

```
Телефон -> HA (entity number "Volume") -> MQTT broker (8883/TLS) -> Mac: volume_agent.py -> osascript
```

- Один Python-файл, єдина залежність — `paho-mqtt` (чистий Python).
- Гучність через вбудований `osascript`, без сторонніх утиліт.
- Автозапуск і перезапуск через `launchd` (LaunchAgent у сесії користувача).
- HA підхоплює пристрій автоматично через MQTT Discovery — YAML писати не треба.

## MQTT-контракт

Префікс `macplayer`, стани retained, availability через LWT.

| Призначення        | Тема                    | Payload            |
|--------------------|-------------------------|--------------------|
| Доступність        | `macplayer/status`      | `online` / `offline` |
| Гучність — команда | `macplayer/volume/set`  | `0`..`100`         |
| Гучність — стан    | `macplayer/volume`      | `0`..`100`         |

Discovery-конфіг публікується при кожному конекті в
`homeassistant/number/macplayer/volume/config` (retained).

## Разова підготовка на боці брокера

Створити MQTT-користувача для Mac (на хості з k3s):

```sh
kubectl exec -n homeassistant deploy/mosquitto -- \
  mosquitto_passwd -b /mosquitto/config/passwd macplayer 'ПАРОЛЬ'
kubectl exec -n homeassistant deploy/mosquitto -- kill -HUP 1   # reload
```

HA вже має MQTT-інтеграцію, націлену на цей брокер — додаткові дії не потрібні.

## Встановлення на Mac

Вимоги: `python3` (`xcode-select --install` або інсталятор з python.org),
`git`, `make`. Для headless-роботи — увімкнути автологін користувача
(System Settings → Users & Groups → Automatically log in as ...).

```sh
git clone <REPO_URL> ~/volumechanger
cd ~/volumechanger
make install                 # venv + config.json + завантаження LaunchAgent
nano config.json             # вписати пароль користувача macplayer
make restart
make logs                    # має з'явитись "connected to broker" і "state volume="
```

Якщо `python3` не в `PATH` або застарілий:

```sh
make install PY=/usr/local/bin/python3
```

Опційно — не давати плеєру засинати:

```sh
sudo pmset -a sleep 0 disablesleep 1
```

## Оновлення (додавання фіч)

Редагуєш `volume_agent.py` локально, пушиш, потім на Mac:

```sh
cd ~/volumechanger && make update      # git pull + deps + перезапуск
```

## Керування сервісом

| Команда         | Дія                                   |
|-----------------|---------------------------------------|
| `make logs`     | живий лог `logs/agent.log`            |
| `make status`   | стан launchd (pid, last exit code)    |
| `make restart`  | перезапустити агент                   |
| `make stop`     | вивантажити LaunchAgent               |
| `make start`    | завантажити LaunchAgent               |
| `make uninstall`| прибрати сервіс (каталог лишається)   |

## Файли

| Файл                          | Призначення                                  |
|-------------------------------|----------------------------------------------|
| `volume_agent.py`             | увесь агент                                  |
| `config.example.json`         | шаблон конфігу (`config.json` у `.gitignore`)|
| `ca.pem`                      | ISRG Root X2 + X1 для перевірки TLS брокера  |
| `requirements.txt`            | `paho-mqtt`                                  |
| `com.u-ai.volume-agent.plist` | шаблон LaunchAgent (`__DIR__` підставляється)|
| `Makefile`                    | install / update / керування сервісом        |

## Плани

- Керування гучністю відтворення YouTube (окрема тема команд, та сама схема
  discovery — додається без ламання наявного).
