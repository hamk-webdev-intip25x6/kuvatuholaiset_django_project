from collections import defaultdict
from django.db.models import Count, F, Q

from gallery.models import Folder, Photo

MAX_FOLDER_DEPTH = Folder.MAX_DEPTH
MAX_TREE_FOLDERS = 500


def _compute_recursive_counts(node_ids, children_id_map, direct_counts, root_ids=None):
    """
    Compute subtree photo counts bottom-up via iterative post-order traversal.

    Guards against corrupted cyclic graphs using `active_path`, `seen_children`,
    and `MAX_FOLDER_DEPTH`, guaranteeing each folder and photo is counted at most once.
    """
    recursive_counts = {}
    traversal_order = list(root_ids or ()) + [nid for nid in node_ids if nid not in set(root_ids or ())]

    for start_id in traversal_order:
        if start_id in recursive_counts:
            continue
        stack = [(start_id, 0, False)]
        active_path = set()
        while stack:
            fid, depth, expanded = stack.pop()
            if fid in recursive_counts:
                continue
            if expanded:
                active_path.discard(fid)
                total = direct_counts.get(fid, 0)
                seen_children = set()
                for cid in children_id_map.get(fid, ()):
                    if cid not in seen_children and cid not in active_path and cid in recursive_counts:
                        seen_children.add(cid)
                        total += recursive_counts[cid]
                recursive_counts[fid] = total
            else:
                if fid in active_path or depth >= MAX_FOLDER_DEPTH:
                    recursive_counts[fid] = direct_counts.get(fid, 0)
                    continue
                active_path.add(fid)
                stack.append((fid, depth, True))
                for cid in children_id_map.get(fid, ()):
                    if cid not in recursive_counts and cid not in active_path:
                        stack.append((cid, depth + 1, False))

    return recursive_counts


def attach_recursive_photo_counts(user, target_folders):
    """
    Populate `.photo_count` with recursive subtree totals for `target_folders` in 2 SQL queries.

    Trade-off: avoids maintaining denormalized ancestor counters (which risk drift on failed
    uploads or concurrent moves) and avoids per-folder N+1 queries or loading Photo objects,
    at the cost of 2 lightweight owner-scoped aggregate queries when invoked outside the
    in-memory tree pass.
    """
    owned_targets = [f for f in (target_folders or ()) if f is not None and f.owner_id == user.id]
    if not owned_targets:
        return {}

    target_ids = [f.id for f in owned_targets]
    all_have_paths = all(bool(getattr(f, 'tree_path', '')) for f in owned_targets)

    subtree_qs = Folder.objects.filter(owner=user)
    if all_have_paths and len(owned_targets) <= 50:
        prefix_q = Q()
        for f in owned_targets:
            prefix_q |= Q(tree_path__startswith=f.tree_path)
        subtree_qs = subtree_qs.filter(prefix_q)

    # Query 1: only scalar (id, parent_id) relationships within authorized subtrees
    rel_rows = list(subtree_qs.values_list('id', 'parent_id'))
    children_id_map = defaultdict(list)
    node_ids = []
    for fid, pid in rel_rows:
        node_ids.append(fid)
        children_id_map[pid].append(fid)

    # Query 2: SQL GROUP BY direct photo counts across those folders (never loads Photo objects)
    direct_counts = dict(
        Photo.objects.filter(owner=user, folder__in=subtree_qs)
        .values('folder_id')
        .annotate(c=Count('id'))
        .values_list('folder_id', 'c')
    )

    recursive_counts = _compute_recursive_counts(
        node_ids=node_ids,
        children_id_map=children_id_map,
        direct_counts=direct_counts,
        root_ids=target_ids,
    )

    for folder in owned_targets:
        folder.photo_count = recursive_counts.get(folder.id, 0)

    return recursive_counts


def build_folder_tree(user, active_folder=None, expanded_ids=None, max_folders=MAX_TREE_FOLDERS):
    """
    Build a bounded, cycle-safe folder tree for a single user with recursive photo counts.

    Safety & performance strategy:
    - Fetches at most `max_folders` (default 500) folders annotated with direct `Count('photos')`
      in one SQL query, then aggregates recursive subtree totals in memory in O(N) time (0 extra queries).
    - When truncated (> `max_folders` folders), falls back to `attach_recursive_photo_counts()`
      (2 aggregate queries) for displayed root/child/tree folders without loading Photo objects.
    - Uses iterative traversal with `visited` / `active_path` sets and `MAX_FOLDER_DEPTH` cap so
      rendering and counting never enter unbounded recursion on corrupted cyclic data.
    """
    requested_expanded = set(expanded_ids or ())

    total_count = Folder.objects.filter(owner=user).count()
    rows = list(
        Folder.objects.filter(owner=user)
        .annotate(photo_count=Count('photos'))
        .order_by(F('parent_id').asc(nulls_first=True), 'name')[:max_folders]
    )
    truncated = total_count > len(rows)

    rows_by_id = {f.id: f for f in rows}
    active_ancestor_ids = set()

    if active_folder is not None and active_folder.owner_id == user.id:
        ancestors = active_folder.get_ancestors()
        active_ancestor_ids = {a.id for a in ancestors}
        for required_id in [a.id for a in ancestors] + [active_folder.id]:
            if required_id not in rows_by_id:
                extra = (
                    Folder.objects.filter(id=required_id, owner=user)
                    .annotate(photo_count=Count('photos'))
                    .first()
                )
                if extra is not None:
                    rows_by_id[extra.id] = extra
                    rows.append(extra)

    effective_expanded_ids = requested_expanded | active_ancestor_ids

    children_map = defaultdict(list)
    children_id_map = defaultdict(list)
    direct_counts = {}
    for folder in rows_by_id.values():
        direct_counts[folder.id] = getattr(folder, 'photo_count', 0) or 0
        if folder.parent_id is None or folder.parent_id in rows_by_id:
            children_map[folder.parent_id].append(folder)
            children_id_map[folder.parent_id].append(folder.id)

    for key in children_map:
        children_map[key].sort(key=lambda f: (f.name.lower(), f.name))

    if not truncated:
        root_folders = list(children_map.get(None, []))
    else:
        root_folders = sorted(
            Folder.objects.filter(owner=user, parent__isnull=True),
            key=lambda f: (f.name.lower(), f.name),
        )

    active_children = []
    if active_folder is not None and active_folder.owner_id == user.id:
        if not truncated:
            active_children = list(children_map.get(active_folder.id, []))
        else:
            active_children = sorted(
                Folder.objects.filter(owner=user, parent=active_folder),
                key=lambda f: (f.name.lower(), f.name),
            )

    if not truncated:
        recursive_counts = _compute_recursive_counts(
            node_ids=list(rows_by_id.keys()),
            children_id_map=children_id_map,
            direct_counts=direct_counts,
            root_ids=[f.id for f in root_folders],
        )
        for folder in rows_by_id.values():
            folder.photo_count = recursive_counts.get(folder.id, 0)
    else:
        count_targets = list({f.id: f for f in (list(rows_by_id.values()) + root_folders + active_children)}.values())
        recursive_counts = attach_recursive_photo_counts(user, count_targets)

    roots = []
    options = []
    visited = set()

    # Iterative DFS stack: (folder, depth, parent_path, target_children_list)
    stack = []
    for root_folder in reversed(children_map.get(None, [])):
        stack.append((root_folder, 0, '', roots))

    while stack:
        folder, depth, parent_path, target_list = stack.pop()
        if folder.id in visited or depth >= MAX_FOLDER_DEPTH:
            continue
        visited.add(folder.id)

        full_path = f"{parent_path} / {folder.name}" if parent_path else folder.name
        child_folders = children_map.get(folder.id, [])
        can_nest = (depth + 1) < MAX_FOLDER_DEPTH
        has_children = bool(child_folders) and can_nest

        node = {
            'folder': folder,
            'depth': depth,
            'children': [],
            'has_children': has_children,
            'is_expanded': has_children and (folder.id in effective_expanded_ids),
            'is_active': active_folder is not None and folder.id == active_folder.id,
            'photo_count': recursive_counts.get(folder.id, getattr(folder, 'photo_count', 0)),
            'full_path': full_path,
        }
        target_list.append(node)

        indent_prefix = ('— ' * depth) if depth > 0 else ''
        options.append({
            'id': folder.id,
            'name': folder.name,
            'depth': depth,
            'full_path': full_path,
            'indented_name': f"{indent_prefix}{folder.name}",
        })

        if can_nest and child_folders:
            for child_folder in reversed(child_folders):
                stack.append((child_folder, depth + 1, full_path, node['children']))

    return {
        'tree': roots,
        'options': options,
        'root_folders': root_folders,
        'active_children': active_children,
        'recursive_counts': recursive_counts,
        'folders_flat': list(rows_by_id.values()),
        'truncated': truncated,
        'limit': max_folders,
        'total_count': total_count,
    }
