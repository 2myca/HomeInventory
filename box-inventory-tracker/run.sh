#!/usr/bin/with-contenv bashio
set -e

# Reserved for the future authenticated gateway integration; never used as
# a redirect or sign-in URL by the unauthenticated legacy app.
export BOXTRACK_GROUNDCORE_ORIGIN="$(bashio::config 'groundcore_origin')"

# GroundCore is the container default. Only an explicit HA configuration may
# launch the legacy single-user server; no fallback on auth/provider errors.
export BOXTRACK_DEPLOYMENT="home-assistant"
if bashio::config.true 'groundcore_authentication_disabled'; then
    export BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED="true"
    bashio::log.info "Home Assistant single-user local mode selected."
else
    export BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED="false"
    bashio::log.fatal "GroundCore mode requested. The authenticated gateway is not yet integrated into this HA add-on; refusing to launch the legacy UI."
    bashio::log.fatal "Re-enable groundcore_authentication_disabled to return to the isolated single-user HA mode."
    exit 1
fi

if ! bashio::services.available "mysql"; then
    bashio::log.fatal "MariaDB service is not available. Please install and start the MariaDB add-on."
    exit 1
fi

export DB_HOST=$(bashio::services "mysql" "host")
export DB_PORT=$(bashio::services "mysql" "port")
export DB_USER=$(bashio::services "mysql" "username")
export DB_PASSWORD=$(bashio::services "mysql" "password")
export DB_NAME="box_inventory"

export VISION_BACKEND=$(bashio::config 'vision_backend')
export ANTHROPIC_API_KEY=$(bashio::config 'anthropic_api_key')
export OLLAMA_URL=$(bashio::config 'ollama_url')
export OLLAMA_MODEL=$(bashio::config 'ollama_model')

# Supervisor token for HA API access (auto-injected when homeassistant_api: true)
export HA_TOKEN="${SUPERVISOR_TOKEN}"

bashio::log.info "Starting Box Inventory Tracker..."
bashio::log.info "Connecting to MariaDB at ${DB_HOST}:${DB_PORT}"
bashio::log.info "Vision backend: ${VISION_BACKEND}"

cd /app

# Initialize/update the source schema before export. No web server, HA area
# sync or inventory writer is started until the snapshot finishes.
python3 -c "from db import init_db, migrate_db; init_db(); migrate_db()"

if bashio::config.true 'migration_export_on_start'; then
    bashio::log.warning "Complete migration export requested: web UI is not running during capture."
    bashio::log.warning "Ensure no other process is writing to this inventory database or image volume."
    if ! python3 full_migration_export.py --writes-paused; then
        bashio::log.fatal "Complete migration export failed. Aborting startup; original data unchanged."
        exit 1
    fi
    bashio::log.info "Complete migration ZIP saved under /share/boxtrack-migration/."
    bashio::log.warning "After retrieving the ZIP, set migration_export_on_start=false to avoid repeat exports on restart."
fi

# Normal HA area sync resumes only after the full export is verified.
python3 -c "from db import sync_ha_areas; sync_ha_areas()"

# Single worker with multiple threads.
# SSE live-sync uses an in-memory client registry (_sse_clients) which must be
# shared across all request handlers — this only works within a single process.
# gthread gives us concurrent request handling via threads within that one process.
# 8 threads handles typical household usage (several simultaneous packers) easily.
exec gunicorn \
    --bind 0.0.0.0:5000 \
    --workers 1 \
    --worker-class gthread \
    --threads 8 \
    --timeout 180 \
    --graceful-timeout 30 \
    --log-level info \
    server:app
