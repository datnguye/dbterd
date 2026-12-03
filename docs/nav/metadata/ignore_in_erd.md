## Decide to exclude Relationship Tests from ERD generated

Add `ignore_in_erd` attribute into your test's meta:
```yaml
version: 2

models:
  - name: your_model
    columns:
      - name: your_column
        tests:
          - relationships_test:
              to: ref('your_other_model')
              field: your_other_column
              meta:
                ignore_in_erd: 1
```

Default value: `0` if the meta config is not specified

!!! note "Only relationship tests need this"
    A test counts as a relationship test by its own name (e.g. `relationships`, or `dbt_utils_relationships_where` for a package test), never by the model or column it sits on. So a `not_null` test on a model called `concept_relationship` is already left out, no `ignore_in_erd` needed. Use this flag when a *real* relationship test shouldn't show up in the diagram.
