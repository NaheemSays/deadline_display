FROM ghcr.io/home-assistant/base:3.24

# Python with the two libraries the app needs: Pillow draws the screen, openpyxl reads and writes Excel.
# tzdata lets the app keep local time (including summer time) from Home Assistant's time zone.
RUN apk add --no-cache python3 py3-pillow py3-openpyxl tzdata \
    || (apk add --no-cache python3 py3-pillow py3-pip tzdata \
        && pip3 install --no-cache-dir --break-system-packages openpyxl)

COPY app /app
# The list of changes, for the app's own "What changed" page. Home Assistant reads the same file.
COPY CHANGELOG.md /app/CHANGELOG.md

CMD [ "python3", "-u", "/app/board.py" ]
