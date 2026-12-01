// Objeto con las expresiones regulares y mensajes de validación para cada tipo de campo
export const expresiones = {
    nombre: {
        expresion: /^\p{L}[\p{L} .'-]*$/u,
        mensajeError:
            "Use letras y separe los nombres con espacios, guiones, puntos o apóstrofes.",
    },
    apellido: {
        expresion: /^\p{L}[\p{L} .'-]*$/u,
        mensajeError:
            "Use letras y separe los apellidos con espacios, guiones, puntos o apóstrofes.",
    },
    usuario: {
        expresion: /^(?!.*[._-]{2})[a-zA-Z0-9][a-zA-Z0-9._-]{2,48}[a-zA-Z0-9]$/,
        mensajeError:
            "El usuario debe tener entre 4 y 50 caracteres (letras, números, puntos o guiones).",
    },
    rolNombre: {
        expresion: /^[a-z][a-z0-9_-]{1,49}$/,
        mensajeError:
            "Use de 2 a 50 caracteres: minúsculas, números, guiones o guiones bajos.",
    },
    password: {
        expresion: /^(?=.*[A-Za-z])(?=.*\d).{8,64}$/,
        mensajeError:
            "La contraseña debe tener al menos 8 caracteres y combinar letras y números.",
    },
    passwordNew: {
        expresion: /^(?=.*[A-Za-z])(?=.*\d).{8,128}$/,
        mensajeError:
            "La contraseña debe tener al menos 8 caracteres y combinar letras y números.",
    },
    passwordConf: {
        expresion: /^(?=.*[A-Za-z])(?=.*\d).{8,64}$/,
        mensajeError:
            "Las contraseñas no coinciden o no cumplen con el formato requerido.",
    },
    cedula: {
        expresion: /^([VEJPG]-?)?[0-9]{5,9}$/i,
        mensajeError:
            "La cédula debe contener entre 5 y 9 dígitos (ej.: 12345678 o V-12345678).",
    },
    rol: {
        expresion: /^[a-z][a-z0-9_-]{1,49}$/,
        mensajeError: "Por favor, seleccione un rol válido.",
    },
    categoria: {
        expresion: /^[A-ZÁÉÍÓÚÑ][a-zA-ZáéíóúñÁÉÍÓÚÑ\s]{2,49}$/,
        mensajeError:
            "La categoría debe iniciar con mayúscula, contener al menos 3 letras y solo puede incluir letras y espacios.",
    },
    codigo: {
        expresion: /^\d{6,11}$/,
        mensajeError:
            "El código debe contener solo números y tener al menos 6 caracteres.",
    },
    telefono: {
        expresion: /^(0?)(412|414|416|424|426|422|212|24[1-9]|25[1-9])\d{7}$/,
        mensajeError:
            'El teléfono debe comenzar con código de área válido (ej: 0412, 0414, 0424, 0212) seguido de 7 dígitos.',
    },
    direccion: {
        expresion: /^[A-Za-zÁÉÍÓÚÑáéíóúñ0-9\s.,#\-°]{10,150}$/,
        mensajeError: "La dirección debe tener entre 10 y 150 caracteres.",
    },
    descripcion: {
        expresion: /^([A-ZÁÉÍÓÚÑ][a-záéíóúñ0-9\s.,#-]{8,})$/,
        mensajeError: "La descripción debe comenzar con mayúscula y tener al menos 9 caracteres.",
    },
    cantidad: {
        expresion: /^([1-9]{1})([0-9]{0,3})?$/,
        mensajeError: "La cantidad debe ser un número entre 1 y 9999.",
    },
    precio: {
        expresion: /^(?!(0|0[.,]0*)$)\d+([.,]\d{1,2})?$/,
        mensajeError: "El precio debe ser un número válido mayor a 0 (ej: 10.50).",
    },
    marca: {
        expresion: /^[A-ZÁÉÍÓÚÑ][a-záéíóúñ\s]{3,20}$/,
        mensajeError: "La marca debe iniciar con mayúscula y tener al menos 4 caracteres.",
    },
    medida: {
        expresion: /^\d+(\.\d+)?\s?(ml|L|g|kg|m|cm|mm|pulg|unid)$/,
        mensajeError: "La unidad de medida no es válida.",
    },
    id_personal: {
        expresion: /^[a-zA-Z0-9]{10,}$/,
        mensajeError: "Identificador inválido.",
    },
    fn: {
        expresion: /^\d{4}-\d{2}-\d{2}$/,
        mensajeError: "Fecha inválida (formato requerido: AAAA-MM-DD).",
    },
    fechaDeCita: {
        expresion: /^\d{4}-\d{2}-\d{2}$/,
        mensajeError: "Fecha inválida (formato requerido: AAAA-MM-DD).",
    },
};

/**
 * Obtiene los elementos auxiliares de validación vinculados al campo (icono check, icono error, mensaje).
 */
export function obtenerElementosCampo(input) {
    const campoCustom =
        input.closest(".campo-custom, .cuenta-campo, .fipca-campo") ||
        input.parentElement;
    if (!campoCustom) return null;

    const pError =
        (input.dataset.validationErrorId
            ? document.getElementById(input.dataset.validationErrorId)
            : null) ||
        campoCustom.querySelector(".p-error-validaciones") ||
        campoCustom.querySelector("[data-validation-error]") ||
        crearMensajeError(input, campoCustom);
    const check = campoCustom.querySelector(".check");
    const error = campoCustom.querySelector(".error");

    return {
        campoCustom: campoCustom,
        pError: pError,
        check: check,
        error: error,
    };
}

function crearMensajeError(input, contenedor) {
    const mensaje = document.createElement("p");
    const id = (input.id || input.name || "campo") + "-error-validacion";
    mensaje.className = "p-error-validaciones d-none";
    mensaje.dataset.validationError = "true";
    mensaje.id = id;
    mensaje.setAttribute("aria-live", "polite");
    contenedor.appendChild(mensaje);

    const descripciones = (input.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter(Boolean);
    if (!descripciones.includes(id)) {
        descripciones.push(id);
        input.setAttribute("aria-describedby", descripciones.join(" "));
    }
    return mensaje;
}

function mostrarError(elementos, input, mensaje) {
    if (elementos.pError) {
        elementos.pError.textContent = mensaje;
        elementos.pError.classList.remove("d-none");
        elementos.pError.hidden = false;
    }
    input.setAttribute("aria-invalid", "true");
    actualizarEstadoInput(input, "incorrecto");
    chulitoYX(elementos.check, elementos.error, "inValido");
}

function limpiarError(elementos, input) {
    if (elementos.pError) {
        elementos.pError.textContent = "";
        elementos.pError.classList.add("d-none");
        elementos.pError.hidden = true;
    }
    input.removeAttribute("aria-invalid");
}

/**
 * Actualiza la visibilidad de los iconos de confirmación y error.
 */
export function chulitoYX(check, error, estado) {
    if (!check || !error) return;

    if (estado === "valido") {
        check.classList.remove("d-none");
        error.classList.add("d-none");
    } else if (estado === "inValido") {
        check.classList.add("d-none");
        error.classList.remove("d-none");
    } else if (estado === "vacio") {
        check.classList.add("d-none");
        error.classList.add("d-none");
    }
}

/**
 * Actualiza el aspecto visual (clases valido / invalido) en el input y sus contenedores.
 */
export function actualizarEstadoInput(input, estado) {
    const esCorrecto = estado === "correcto";
    const esIncorrecto = estado === "incorrecto";

    input.classList.toggle("valido", esCorrecto);
    input.classList.toggle("invalido", esIncorrecto);
    input.classList.toggle("is-valid", esCorrecto);
    input.classList.toggle("is-invalid", esIncorrecto);

    if (input.parentElement) {
        input.parentElement.classList.toggle("valido", esCorrecto);
        input.parentElement.classList.toggle("invalido", esIncorrecto);
    }

    const campoCustom = input.closest(".campo-custom");
    if (campoCustom && campoCustom !== input.parentElement) {
        campoCustom.classList.toggle("valido", esCorrecto);
        campoCustom.classList.toggle("invalido", esIncorrecto);
    }
}

/**
 * Valida un campo de tipo <select>.
 */
export function validarSelect(select, elementos, campos, formulario, attExpresion) {
    const valor = select.value ? select.value.trim() : "";
    const regDef = expresiones[attExpresion];

    const esInvalido =
        valor === "" ||
        valor === "selection" ||
        (regDef && !regDef.expresion.test(valor));

    if (esInvalido) {
        mostrarError(
            elementos,
            select,
            regDef && regDef.mensajeError
                ? regDef.mensajeError
                : "Por favor, seleccione una opción válida."
        );
        if (campos) campos[select.name] = false;
        return false;
    } else {
        limpiarError(elementos, select);
        chulitoYX(elementos.check, elementos.error, "valido");
        actualizarEstadoInput(select, "correcto");
        if (campos) campos[select.name] = true;
        return true;
    }
}

/**
 * Valida un campo individual (texto, contraseña, etc.).
 */
export function validarCampo(
    expresion,
    input,
    campo,
    campos,
    formulario,
    elementos,
    mensajeError,
    valorAValidar
) {
    const valorOriginal =
        valorAValidar !== undefined ? valorAValidar : input.value || "";
    const valor =
        input.type === "password" ? valorOriginal : valorOriginal.trim();

    // Caso especial: Confirmación de contraseña
    if (campo === "passwordConf") {
        const inputPassword = formulario ? formulario.elements["password"] : null;
        const valorPassword = inputPassword ? inputPassword.value : "";

        if (valor === "") {
            if (!input.required) {
                limpiarError(elementos, input);
                actualizarEstadoInput(input, "limpio");
                chulitoYX(elementos.check, elementos.error, "vacio");
                if (campos) campos[campo] = true;
                return true;
            }

            mostrarError(elementos, input, "Por favor confirme la contraseña.");
            if (campos) campos[campo] = false;
            return false;
        }

        if (valor !== valorPassword) {
            mostrarError(elementos, input, "Las contraseñas no coinciden.");
            if (campos) campos[campo] = false;
            return false;
        }

        if (expresion && !expresion.test(valor)) {
            mostrarError(elementos, input, mensajeError);
            if (campos) campos[campo] = false;
            return false;
        }

        // Si coincide y cumple formato
        limpiarError(elementos, input);
        actualizarEstadoInput(input, "correcto");
        chulitoYX(elementos.check, elementos.error, "valido");
        if (campos) campos[campo] = true;
        return true;
    }

    // Si el campo está vacío
    if (valor === "") {
        if (input.required) {
            mostrarError(elementos, input, "Este campo es obligatorio.");
            if (campos) campos[campo] = false;
            return false;
        } else {
            // Campo opcional vacío: estado limpio
            limpiarError(elementos, input);
            actualizarEstadoInput(input, "limpio");
            chulitoYX(elementos.check, elementos.error, "vacio");
            if (campos) campos[campo] = true;
            return true;
        }
    }

    // Verificación contra la expresión regular
    if (expresion && expresion.test(valor)) {
        actualizarEstadoInput(input, "correcto");
        limpiarError(elementos, input);
        chulitoYX(elementos.check, elementos.error, "valido");
        if (campos) campos[campo] = true;

        // Si modificó 'password' y existe 'passwordConf' con datos, revalidar confirmación
        if (campo === "password" && formulario && formulario.elements["passwordConf"]) {
            const confInput = formulario.elements["passwordConf"];
            if (confInput.value) {
                validarUnInput(confInput, formulario, campos);
            }
        }
        return true;
    } else {
        mostrarError(elementos, input, mensajeError);
        if (campos) campos[campo] = false;
        return false;
    }
}

/**
 * Valida un input específico del formulario.
 */
export function validarUnInput(input, formulario, campos) {
    const nombreCampo = input.name;
    if (!nombreCampo) return true;

    const elementos = obtenerElementosCampo(input);
    if (!elementos) return true;

    const nombreRegla = input.dataset.validacion || nombreCampo;
    const regDef = expresiones[nombreRegla];

    if (input.tagName === "SELECT") {
        return validarSelect(input, elementos, campos, formulario, nombreRegla);
    }

    const valor = input.type === "password" ? input.value : input.value.trim();
    if (!valor) {
        if (input.required) {
            mostrarError(elementos, input, "Este campo es obligatorio.");
            if (campos) campos[nombreCampo] = false;
            return false;
        }
        limpiarError(elementos, input);
        actualizarEstadoInput(input, "limpio");
        chulitoYX(elementos.check, elementos.error, "vacio");
        if (campos) campos[nombreCampo] = true;
        return true;
    }

    if (regDef && !regDef.expresion.test(valor)) {
        mostrarError(elementos, input, regDef.mensajeError);
        if (campos) campos[nombreCampo] = false;
        return false;
    }

    const validez = input.validity;
    let mensajeRestriccion = "";
    if (validez.typeMismatch) {
        mensajeRestriccion = "Revise el formato de este campo.";
    } else if (validez.tooShort) {
        mensajeRestriccion = "El contenido no alcanza la longitud mínima.";
    } else if (validez.tooLong) {
        mensajeRestriccion = "El contenido supera la longitud permitida.";
    } else if (validez.patternMismatch) {
        mensajeRestriccion =
            input.dataset.mensajePattern || "Revise el formato de este campo.";
    } else if (validez.rangeUnderflow || validez.rangeOverflow) {
        mensajeRestriccion = "El valor está fuera del rango permitido.";
    } else if (validez.badInput) {
        mensajeRestriccion = "Ingrese un valor válido.";
    }

    if (mensajeRestriccion) {
        mostrarError(elementos, input, mensajeRestriccion);
        if (campos) campos[nombreCampo] = false;
        return false;
    }

    const campoCoincidencia = input.dataset.matchField;
    if (campoCoincidencia && formulario) {
        const campoReferencia = Array.from(formulario.elements).find(
            (control) => control.name === campoCoincidencia
        );
        if (campoReferencia && valor !== campoReferencia.value) {
            mostrarError(
                elementos,
                input,
                input.dataset.matchMessage || "Los valores no coinciden."
            );
            if (campos) campos[nombreCampo] = false;
            return false;
        }
    }

    const campoDiferente = input.dataset.differentField;
    if (campoDiferente && formulario) {
        const campoReferencia = Array.from(formulario.elements).find(
            (control) => control.name === campoDiferente
        );
        if (campoReferencia && valor === campoReferencia.value) {
            mostrarError(
                elementos,
                input,
                input.dataset.differentMessage ||
                    "Este valor debe ser diferente."
            );
            if (campos) campos[nombreCampo] = false;
            return false;
        }
    }

    const campoAnterior = input.dataset.afterField;
    if (campoAnterior && formulario) {
        const referencia = Array.from(formulario.elements).find(
            (control) => control.name === campoAnterior
        );
        if (
            referencia &&
            referencia.value &&
            input.value < referencia.value
        ) {
            mostrarError(
                elementos,
                input,
                input.dataset.afterMessage ||
                    "La fecha final debe ser igual o posterior a la inicial."
            );
            if (campos) campos[nombreCampo] = false;
            return false;
        }
    }

    limpiarError(elementos, input);
    actualizarEstadoInput(input, "correcto");
    chulitoYX(elementos.check, elementos.error, "valido");
    if (campos) campos[nombreCampo] = true;
    return true;
}

/**
 * Restablece las clases y mensajes de validación de un formulario a su estado inicial.
 */
export function limpiarValidacionFormulario(formulario, campos) {
    if (!formulario) return;
    const inputs = formulario.querySelectorAll(".input-validar");

    inputs.forEach((input) => {
        input.classList.remove("valido", "invalido", "is-valid", "is-invalid");
        if (input.parentElement) {
            input.parentElement.classList.remove("valido", "invalido");
        }

        const elementos = obtenerElementosCampo(input);
        if (elementos) {
            if (elementos.campoCustom) {
                elementos.campoCustom.classList.remove("valido", "invalido");
            }
            if (elementos.pError) {
                elementos.pError.classList.add("d-none");
                elementos.pError.textContent = "";
            }
            input.removeAttribute("aria-invalid");
            chulitoYX(elementos.check, elementos.error, "vacio");
        }

        if (campos && input.name) {
            campos[input.name] = false;
        }
    });
}

/**
 * Inicializa la validación en vivo para un formulario con inputs con clase .input-validar.
 * Devuelve un controlador con métodos para verificar y limpiar el formulario.
 */
export function inicializarValidacionFormulario(formulario) {
    if (!formulario) return null;
    const campos = {};
    const inputs = formulario.querySelectorAll(".input-validar");

    inputs.forEach((input) => {
        if (input.name) {
            campos[input.name] = false;
        }

        const manejadorEvento = () => {
            validarUnInput(input, formulario, campos);
        };

        input.addEventListener("input", manejadorEvento);
        input.addEventListener("blur", manejadorEvento);

        if (input.tagName === "SELECT") {
            input.addEventListener("change", manejadorEvento);
        }

        input.addEventListener("input", function () {
            inputs.forEach((dependiente) => {
                if (
                    dependiente.dataset.matchField === input.name ||
                    dependiente.dataset.differentField === input.name ||
                    dependiente.dataset.afterField === input.name
                ) {
                    if (dependiente.value) {
                        validarUnInput(dependiente, formulario, campos);
                    }
                }
            });
        });
    });

    // Función verificadora completa (ejecutada antes de submit)
    const verificar = function verificarFormulario() {
        let todosValidos = true;
        let primerInvalido = null;
        inputs.forEach((input) => {
            const esValido = validarUnInput(input, formulario, campos);
            if (!esValido) {
                todosValidos = false;
                if (!primerInvalido) primerInvalido = input;
            }
        });
        if (primerInvalido) primerInvalido.focus();
        return todosValidos;
    };

    // Propiedades adicionales en el objeto retornado
    verificar.verificar = verificar;
    verificar.limpiar = function () {
        limpiarValidacionFormulario(formulario, campos);
    };
    verificar.campos = campos;

    return verificar;
}

// Compatibilidad con scripts no modulares
if (typeof window !== "undefined") {
    window.FipcaValidaciones = {
        expresiones,
        inicializarValidacionFormulario,
        limpiarValidacionFormulario,
        validarUnInput,
        validarCampo,
        validarSelect,
        chulitoYX,
    };
}
