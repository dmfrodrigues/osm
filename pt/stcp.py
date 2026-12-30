#!/usr/bin/env python3

from impl.common import (
    DiffDict,
    distance,
    fetch_html_data,
    fetch_json_data,
    fixup_coords,
    overpass_query,
    titleize,
    write_diff,
)
from requests.exceptions import HTTPError


def fetch_data():
    linhas_tree = fetch_html_data("https://stcp.pt/pt/linhas")
    linhas_numeros = [
        "".join(line.itertext())
        for line in linhas_tree.xpath('//span[contains(concat(" ", normalize-space(@class), " "), " line-number ")]')
    ]

    direcoes = [0, 1]

    linhas = {}

    for linha_numero in linhas_numeros:
        for direcao in direcoes:
            try:
                paragens_response = fetch_json_data(
                    f"https://stcp.pt/api/route/{linha_numero}/stops/direction?direction_id={direcao}"
                )
            except HTTPError:
                print(f"Failed to fetch stops for linha {linha_numero} direcao {direcao}")
                continue

            if not paragens_response:
                continue

            paragens = paragens_response["stops"]
            if len(paragens) == 0:
                continue

            if linha_numero not in linhas:
                linhas[linha_numero] = {}
            linhas[linha_numero][direcao] = paragens

    paragens = {}
    for linha_numero, direcoes_dict in linhas.items():
        for direcao in direcoes_dict:
            for paragem in direcoes_dict[direcao]:
                if paragem["stop_id"] not in paragens:
                    paragens[paragem["stop_id"]] = {
                        "id": paragem["stop_id"],
                        "name": paragem["stop_name"],
                        "lat": paragem["stop_lat"],
                        "lon": paragem["stop_lon"],
                        "route_ref": set(),
                    }
                paragens[paragem["stop_id"]]["route_ref"].add(linha_numero)

    return paragens


if __name__ == "__main__":
    new_data = fetch_data()

    old_data = [
        DiffDict(e)
        for e in overpass_query("""
(
  node(area.country)[highway=bus_stop][public_transport=platform][operator~"Sociedade de Transportes Colectivos do Porto"];
  node(area.country)[railway=tram_stop][operator~"Sociedade de Transportes Colectivos do Porto"];
);
"""
        )
    ]

    new_node_id = -10000
    old_node_ids = {d.data["id"] for d in old_data}

    for public_id, nd in new_data.items():
        d = next((od for od in old_data if public_id in od["ref"].split(";") or public_id in od["ref:PT:stcp"].split(";")), None)
        coord = fixup_coords(nd["lat"], nd["lon"])
        if d is None:
            d = DiffDict()
            d.data["type"] = "node"
            d.data["id"] = str(new_node_id)
            d.data["lat"], d.data["lon"] = coord
            old_data.append(d)
            new_node_id -= 1
        else:
            old_node_ids.discard(d.data["id"])

        d["highway"] = "bus_stop"
        d["public_transport"] = "platform"
        d["name"] = titleize(nd["name"])

        if not d["operator"]:
            d["operator"] = "Sociedade de Transportes Colectivos do Porto"

        if d["operator"] == "Sociedade de Transportes Colectivos do Porto":
            if public_id not in d["ref"].split(";"):
                d["ref"] = ";".join([d["ref"], public_id]) if d["ref"] else public_id
        else:
            if public_id not in d["ref:PT:stcp"].split(";"):
                d["ref:PT:stcp"] = ";".join([d["ref:PT:stcp"], public_id]) if d["ref:PT:stcp"] else public_id

        if not d["route_ref"]:
            d["route_ref"] = ";".join(nd["route_ref"])
        else:
            route_refs = set(d["route_ref"].split(";"))
            route_refs.update(nd["route_ref"])
            d["route_ref"] = ";".join(route_refs)

    for d in old_data:
        if d.data["id"] in old_node_ids:
            d.kind = "del"

    old_data.sort(key=lambda d: d["ref"])

    write_diff("STCP", "ref", old_data)
