-- Initial ordinary household inventory schema. Run explicitly as the
-- provisioned boxtrack_inventory role, in a transaction. No HA/staging access.
-- The platform provisions the schema; this migration owns only its tables.
CREATE TABLE boxtrack_inventory.locations (
    group_id uuid NOT NULL CHECK (
        (get_byte(uuid_send(group_id), 6) >> 4) = 7
        AND (get_byte(uuid_send(group_id), 8) & 192) = 128
    ),
    id uuid NOT NULL,
    name text NOT NULL,
    parent_id uuid,
    PRIMARY KEY (group_id, id),
    FOREIGN KEY (group_id, parent_id)
        REFERENCES boxtrack_inventory.locations (group_id, id),
    CHECK (id <> parent_id)
);

CREATE TABLE boxtrack_inventory.containers (
    group_id uuid NOT NULL CHECK (
        (get_byte(uuid_send(group_id), 6) >> 4) = 7
        AND (get_byte(uuid_send(group_id), 8) & 192) = 128
    ),
    id uuid NOT NULL,
    number integer NOT NULL CHECK (number > 0),
    label text,
    description text,
    location_id uuid,
    move_status text,
    PRIMARY KEY (group_id, id),
    UNIQUE (group_id, number),
    FOREIGN KEY (group_id, location_id)
        REFERENCES boxtrack_inventory.locations (group_id, id)
);

CREATE TABLE boxtrack_inventory.catalogue_items (
    group_id uuid NOT NULL CHECK (
        (get_byte(uuid_send(group_id), 6) >> 4) = 7
        AND (get_byte(uuid_send(group_id), 8) & 192) = 128
    ),
    id uuid NOT NULL,
    name text NOT NULL,
    upc text,
    category text,
    PRIMARY KEY (group_id, id)
);

CREATE TABLE boxtrack_inventory.placements (
    group_id uuid NOT NULL CHECK (
        (get_byte(uuid_send(group_id), 6) >> 4) = 7
        AND (get_byte(uuid_send(group_id), 8) & 192) = 128
    ),
    id uuid NOT NULL,
    item_id uuid NOT NULL,
    container_id uuid,
    location_id uuid,
    location_note text,
    quantity integer NOT NULL CHECK (quantity >= 0),
    notes text,
    PRIMARY KEY (group_id, id),
    FOREIGN KEY (group_id, item_id)
        REFERENCES boxtrack_inventory.catalogue_items (group_id, id),
    FOREIGN KEY (group_id, container_id)
        REFERENCES boxtrack_inventory.containers (group_id, id),
    FOREIGN KEY (group_id, location_id)
        REFERENCES boxtrack_inventory.locations (group_id, id)
);

CREATE INDEX locations_parent_idx ON boxtrack_inventory.locations (group_id, parent_id);
CREATE INDEX containers_location_idx ON boxtrack_inventory.containers (group_id, location_id);
CREATE INDEX placements_container_idx ON boxtrack_inventory.placements (group_id, container_id);
CREATE INDEX placements_item_idx ON boxtrack_inventory.placements (group_id, item_id);
CREATE INDEX placements_location_idx ON boxtrack_inventory.placements (group_id, location_id);

-- Defence in depth only. The application MUST verify the GroundCore decision
-- before setting a transaction-local group. The setting is not authentication.
-- FORCE applies even to table owners (except superusers/BYPASSRLS).
DO $$
DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['locations', 'containers', 'catalogue_items', 'placements']
    LOOP
        EXECUTE format('ALTER TABLE boxtrack_inventory.%I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE boxtrack_inventory.%I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format(
            'CREATE POLICY household_scope ON boxtrack_inventory.%I USING
             (group_id = nullif(current_setting(''boxtrack.group_id'', true), '''')::uuid)
             WITH CHECK
             (group_id = nullif(current_setting(''boxtrack.group_id'', true), '''')::uuid)',
            table_name
        );
    END LOOP;
END
$$;
