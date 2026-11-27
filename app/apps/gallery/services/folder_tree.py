from collections import defaultdict
from django.db.models import Count, F

from gallery.models import Folder

MAX_FOLDER_DEPTH = Folder.MAX_DEPTH
MAX_TREE_FOLDERS = 500


def build_folder_tree(user, active_folder=None, expanded_ids=None, max_folders=MAX_TREE_FOLDERS):
    """
    Build a bounded, cycle-safe folder tree for a single user using one flat query.

    Safety strategy for large datasets:
    - Fetches at most `max_folders` (default 500) folders ordered by name instead of
      issuing unbounded recursive per-node queries.
    - Ensures `active_folder` and its ancestor chain are always included and expanded
      even when the folder list is truncated.
    - Uses iterative traversal with a `visited` set and `MAX_FOLDER_DEPTH` cap so
      rendering never enters unbounded recursion.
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
    for folder in rows_by_id.values():
        if folder.parent_id is None or folder.parent_id in rows_by_id:
            children_map[folder.parent_id].append(folder)

    for key in children_map:
        children_map[key].sort(key=lambda f: (f.name.lower(), f.name))

    if not truncated:
        root_folders = list(children_map.get(None, []))
    else:
        root_folders = sorted(
            Folder.objects.filter(owner=user, parent__isnull=True).annotate(photo_count=Count('photos')),
            key=lambda f: (f.name.lower(), f.name),
        )

    active_children = []
    if active_folder is not None and active_folder.owner_id == user.id:
        if not truncated:
            active_children = list(children_map.get(active_folder.id, []))
        else:
            active_children = sorted(
                Folder.objects.filter(owner=user, parent=active_folder).annotate(photo_count=Count('photos')),
                key=lambda f: (f.name.lower(), f.name),
            )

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
            'photo_count': getattr(folder, 'photo_count', 0),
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
        'truncated': truncated,
        'limit': max_folders,
        'total_count': total_count,
    }
