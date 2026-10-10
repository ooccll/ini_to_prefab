bool isComponent(const ordered_json& o) {
    if (!o.is_object() || !o.contains("__type__") || !o["__type__"].is_string() || o.contains("data"))
        return false;
    const auto type = o["__type__"].get<std::string>();
    if (type == "cc.Node" || type == "cc.Prefab" || type == "cc.PrefabInfo") return false;
    if (type.rfind("cc.", 0) == 0) return true;
    // Creator script class IDs: full UUID, or compressed 22/23-character UUID.
    static const std::regex scriptId(
        "^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|"
        "[0-9a-fA-F]{2}[A-Za-z0-9+/]{20}|[0-9a-fA-F]{5}[A-Za-z0-9+/]{18})$");
    if (!std::regex_match(type, scriptId)) return false;
    // A value object with a UUID-shaped type is not a component without an owner.
    return (o.contains("node") && refId(o["node"]) >= 0) ||
           (o.contains("_node") && refId(o["_node"]) >= 0);
}
